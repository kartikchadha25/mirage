"""FastAPI app: the two-pane UI plus a small JSON API over the engine.

Runs are kept in memory only (ZoomInfo's terms ban automated caching), so a
restart clears them.
"""
import threading
import time
from datetime import date
from typing import Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import privacy, shared_demo
from .assistant import EXAMPLES, Assistant
from .book import load_book
from .config import DATA_DIR, ROOT, load_json, load_settings as _load_settings
from .engine import Run
from .hub.hub import Hub
from .workspace import Workspace
from .writer import make_writer
from .zoominfo import ZoomInfoError, make_client

GUARD = shared_demo.GUARD


def load_settings():
    """Settings, switched to stand-in when a shared demo's ZoomInfo balance is below its floor."""
    return GUARD.settings(_load_settings())

app = FastAPI(title="Mirage")
RUNS: Dict[str, Run] = {}
WEB = ROOT / "web"
STATE: Dict = {"client": None, "client_mode": None, "workspace": None, "latest_run": None, "latest_day": None,
                 "latest_mode": None, "review_status": "idle", "hub": None}


def _client(s):
    """One live ZoomInfo client per process: a new token revokes the previous one, so the review and
    Find audiences share a client. Stand-in runs get a fresh client each time so their state starts clean."""
    if s.mode != "live":
        return make_client(s)
    if STATE["client"] is None or STATE["client_mode"] != s.mode:
        STATE["client"], STATE["client_mode"] = make_client(s), s.mode
    return STATE["client"]


def _workspace() -> Workspace:
    s = load_settings()
    ws = STATE["workspace"]
    if ws is None or ws.mode != s.mode:
        try:
            client = _client(s)
        except ZoomInfoError as e:
            raise HTTPException(400, str(e))
        privacy.SHORT_NAMES = s.mode == "live"
        ws = Workspace(client, DATA_DIR / ("live" if s.mode == "live" else "standin"), s.mode)
        STATE["workspace"] = ws
    return ws


class RunRequest(BaseModel):
    budget: Optional[int] = None
    top_k: Optional[int] = None


class DecisionRequest(BaseModel):
    action_id: str
    decision: str


class ApproveRequest(BaseModel):
    person_id: str


class PickRequest(BaseModel):
    account_id: str
    company_id: str


class AskRequest(BaseModel):
    question: str


class ChatDecision(BaseModel):
    turn_id: str
    approve: bool


class FindCompaniesRequest(BaseModel):
    name: str
    region: str = ""


class FindContactsRequest(BaseModel):
    account_ids: List[str] = []
    companies: List[Dict] = []
    regions: List[str] = []
    functions: List[str] = []
    levels: List[str] = []


class VerifyRequest(BaseModel):
    person_id: str


class AudienceRequest(BaseModel):
    name: str
    person_ids: List[str]


def _get(run_id: str) -> Run:
    run = RUNS.get(run_id)
    if not run:
        raise HTTPException(404, "Unknown run (runs live in memory and clear on restart)")
    return run


@app.get("/api/config")
def config():
    _ensure_today()
    s = load_settings()
    seller = load_json("seller.json")
    return {"mode": s.mode, "live_ready": s.live_ready, "writer": "claude" if s.claude_enabled else "template",
            "budget": s.run_credit_budget, "top_k": seller.get("top_k_accounts", 3), "seller": seller["company"],
            "gated_tools": s.standin_gated_tools if s.mode == "standin" else [],
            "assistant": "claude" if s.claude_enabled else "scripted", "examples": EXAMPLES,
            "shared_demo": GUARD.status()}



@app.post("/api/runs")
def create_run(req: RunRequest):
    if not shared_demo.enabled():
        return _create_run(req)
    return _shared_review()


def _shared_review() -> Dict:
    """Shared link: one review per day, reused by every visitor, so opening the review costs nothing more."""
    with shared_demo.LOCK:
        run = RUNS.get(STATE["latest_run"] or "")
        if run and STATE["latest_day"] == date.today() and STATE["latest_mode"] == load_settings().mode:
            out = run.to_dict()
            if out["metrics"]["resolved"]:  # a review that failed (for example on auth) is retried, not shared
                return out
        STATE["review_status"] = "running"
        try:
            out = _create_run(RunRequest(budget=None, top_k=None))
        except Exception:
            STATE["review_status"] = "failed"
            raise
        STATE["review_status"] = "ready" if out["metrics"]["resolved"] else "failed"
        if out["metrics"]["resolved"]:
            try:
                _run_hub(RUNS[STATE["latest_run"]])
                _stage_shared_hub()
            except Exception as e:  # the review still stands; the hub shows the error
                STATE["hub_error"] = f"{type(e).__name__}: {e}"
        return out


def _stage_shared_hub() -> None:
    """Shared link: take the hub to where the demo video ends, so no page opens empty. Decide on the first
    book account (free calls only), send the allowed emails (simulated), and have a buyer accept the first
    answered exchange request. Each step is skipped on its own if it fails."""
    h = _hub()
    if not h.ran:
        return
    accounts, _ = load_book(DATA_DIR / ("live" if h.mode == "live" else "standin"))
    steps = []
    if accounts and not h.decisions:
        a = accounts[0]
        steps.append(lambda: h.decide(a.name, a.domain or ""))
    steps.append(h.send)
    answered = [r for r in h.requests if r.get("response") and not r.get("revealed")]
    if answered:
        steps.append(lambda: h.accept(answered[0]["request_id"]))
    for step in steps:
        try:
            step()
        except Exception as e:
            STATE["hub_error"] = f"{type(e).__name__}: {e}"
    GUARD.note_balance(h.client)


@app.on_event("startup")
def _prepare_shared_review() -> None:
    """A free host sleeps when idle and loses the in-memory review, so a shared link starts today's review
    as soon as it wakes. The first visitor sees it being prepared instead of an empty Home."""
    _ensure_today()


def _ensure_today() -> None:
    """Shared link: start today's review in the background if there isn't one yet. Called at startup and on
    each config or workspace request, so a server kept awake rolls over to a new review each day. After a
    failed attempt it waits 30 minutes before trying again."""
    if not shared_demo.enabled() or STATE["review_status"] == "running":
        return
    if STATE["latest_day"] == date.today() and STATE["review_status"] == "ready":
        return
    now = time.time()
    if STATE["review_status"] == "failed" and now - STATE.get("last_attempt", 0) < 1800:
        return
    STATE["review_status"], STATE["last_attempt"] = "running", now

    def work():
        try:
            _shared_review()
        except Exception:  # the visitor can still run it from Account review, which shows the error
            STATE["review_status"] = "failed"
    threading.Thread(target=work, daemon=True).start()


def _create_run(req: RunRequest):
    s = load_settings()
    seller = load_json("seller.json")
    try:
        client = _client(s)
    except ZoomInfoError as e:
        raise HTTPException(400, str(e))
    folder = DATA_DIR / ("live" if s.mode == "live" else "standin")
    privacy.SHORT_NAMES = s.mode == "live"  # real people: first name and last initial on screen
    accounts, contacts = load_book(folder)
    as_of = date.fromisoformat(client.world["as_of"]) if hasattr(client, "world") else date.today()
    budget = s.run_credit_budget if req.budget is None else max(0, min(req.budget, 200))
    top_k = seller.get("top_k_accounts", 3) if req.top_k is None else max(1, min(req.top_k, 5))
    run = Run(client, accounts, contacts, seller, load_json("seats.json"), load_json("scoring.json"),
              budget=budget, top_k=top_k, as_of=as_of, writer=make_writer(s.anthropic_api_key)).execute()
    run.assistant = Assistant(run, s.anthropic_api_key)
    if shared_demo.enabled():
        RUNS.clear()  # a shared link keeps only today's run in memory
    RUNS[run.run_id] = run
    STATE["latest_run"], STATE["latest_day"], STATE["latest_mode"] = run.run_id, date.today(), s.mode
    GUARD.note_balance(client)
    _workspace().run = run
    return run.to_dict()


@app.get("/api/workspace")
def workspace():
    _ensure_today()
    out = _workspace().to_dict()
    out["latest_run"] = STATE["latest_run"] if STATE["latest_run"] in RUNS else None
    out["review_status"] = STATE["review_status"]
    out["research_checks"] = load_json("research_checks.json")
    seller = load_json("seller.json")
    out["seller"] = {k: seller.get(k) for k in ("company", "product", "scoop_topic_ids", "_scoop_topics_note",
                                                 "relevance_keywords", "signal_window_days", "top_k_accounts")}
    return out


@app.post("/api/find/companies")
def find_companies(req: FindCompaniesRequest):
    return _workspace().find_companies(req.name, req.region)


@app.post("/api/find/contacts")
def find_contacts(req: FindContactsRequest):
    return _workspace().find_contacts(req.account_ids, req.companies, req.regions, req.functions, req.levels)


def _paid(estimate: int, fn):
    """Run a visitor's paid action under the shared demo's daily credit cap."""
    blocked = GUARD.check_paid()
    if blocked:
        raise HTTPException(429, blocked)
    client = STATE["client"]
    before = getattr(client, "credits_remaining", None)
    res = fn()
    after = getattr(client, "credits_remaining", None)
    seen = int(round(before - after)) if before is not None and after is not None else 0
    GUARD.add_paid(max(seen, estimate))
    GUARD.note_balance(client)
    return res


@app.post("/api/find/verify")
def find_verify(req: VerifyRequest):
    res = _paid(1, lambda: _workspace().verify(req.person_id))
    if not res["ok"]:
        raise HTTPException(400, res["error"])
    return res


@app.post("/api/audiences")
def save_audience(req: AudienceRequest):
    res = _workspace().save_audience(req.name, req.person_ids)
    if not res["ok"]:
        raise HTTPException(400, res["error"])
    return res


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    return _get(run_id).to_dict()


@app.post("/api/runs/{run_id}/approve-credits")
def approve_credits(run_id: str, req: ApproveRequest):
    run = _get(run_id)
    res = _paid(1, lambda: run.approve_credits(req.person_id))
    if not res["ok"]:
        raise HTTPException(400, res["error"])
    return run.to_dict()


@app.post("/api/runs/{run_id}/decide")
def decide(run_id: str, req: DecisionRequest):
    run = _get(run_id)
    res = run.decide(req.action_id, req.decision)
    if not res["ok"]:
        raise HTTPException(400, res["error"])
    return run.to_dict()


@app.post("/api/runs/{run_id}/pick-company")
def pick_company(run_id: str, req: PickRequest):
    run = _get(run_id)
    res = _paid(5, lambda: run.pick_company(req.account_id, req.company_id))
    if not res["ok"]:
        raise HTTPException(400, res["error"])
    return run.to_dict()


@app.post("/api/runs/{run_id}/ask")
def ask(run_id: str, req: AskRequest):
    run = _get(run_id)
    blocked = GUARD.check_question()
    if blocked:
        raise HTTPException(429, blocked)
    run.assistant.ask(req.question)
    return run.to_dict()


@app.post("/api/runs/{run_id}/ask/decide")
def ask_decide(run_id: str, req: ChatDecision):
    run = _get(run_id)
    res = (_paid(1, lambda: run.assistant.decide(req.turn_id, True)) if req.approve
           else run.assistant.decide(req.turn_id, False))
    if not res["ok"]:
        raise HTTPException(400, res["error"])
    return run.to_dict()


@app.post("/api/runs/{run_id}/close-loop")
def close_loop(run_id: str):
    run = _get(run_id)
    sent = run.close_loop()
    out = run.to_dict()
    out["last_sent"] = sent["sent"]
    return out


# Agent Hub -----------------------------------------------------------------------

class HubDecideRequest(BaseModel):
    name: str
    domain: str = ""
    company_id: str = ""


class HubPolicyRequest(BaseModel):
    policy_id: str
    enabled: Optional[bool] = None
    window_days: Optional[int] = None


class HubAcceptRequest(BaseModel):
    request_id: str


def _hub() -> Hub:
    s = load_settings()
    h = STATE["hub"]
    if h is None or h.mode != s.mode or getattr(h, "day", None) != date.today():
        try:
            client = _client(s)
        except ZoomInfoError as e:
            raise HTTPException(400, str(e))
        folder = DATA_DIR / ("live" if s.mode == "live" else "standin")
        privacy.SHORT_NAMES = s.mode == "live"
        accounts, _ = load_book(folder)
        as_of = date.fromisoformat(client.world["as_of"]) if hasattr(client, "world") else date.today()
        h = Hub(client, s.mode, load_json("seller.json"), load_json("seats.json"), load_json("scoring.json"),
                as_of, accounts)
        h.day = date.today()
        STATE["hub"] = h
    return h


def _run_hub(run: Run) -> Hub:
    h = _hub()
    h.run_agents(run)
    GUARD.note_balance(h.client)
    return h


def _hub_view() -> Dict:
    out = _hub().to_dict()
    out["review_status"] = STATE["review_status"]
    out["error"] = STATE.get("hub_error")
    return out


@app.get("/api/hub")
def hub_state():
    _ensure_today()
    return _hub_view()


@app.post("/api/hub/run")
def hub_run():
    """Runs every agent once. The shared link runs them with the daily review instead."""
    if shared_demo.enabled():
        if not _hub().ran:
            _shared_review()
            run = RUNS.get(STATE["latest_run"] or "")
            if run is not None and not _hub().ran:  # today's review already existed
                _run_hub(run)
                _stage_shared_hub()
        return _hub_view()
    run = RUNS.get(STATE["latest_run"] or "")
    if run is None or STATE["latest_mode"] != load_settings().mode:
        _create_run(RunRequest())
        run = RUNS[STATE["latest_run"]]
    try:
        _run_hub(run)
    except ZoomInfoError as e:
        raise HTTPException(400, str(e))
    return _hub_view()


@app.post("/api/hub/decide")
def hub_decide(req: HubDecideRequest):
    name = (req.name or "").strip()[:80]
    if not name:
        raise HTTPException(400, "Enter a company name or domain")
    blocked = GUARD.check_question()
    if blocked:
        raise HTTPException(429, blocked)
    try:
        _hub().decide(name, (req.domain or "").strip()[:80], (req.company_id or "").strip()[:40])
    except ZoomInfoError as e:
        raise HTTPException(400, str(e))
    return _hub_view()


@app.post("/api/hub/policy")
def hub_policy(req: HubPolicyRequest):
    res = _hub().set_policy(req.policy_id, req.enabled, req.window_days)
    if not res["ok"]:
        raise HTTPException(400, res["error"])
    return _hub_view()


@app.post("/api/hub/send")
def hub_send():
    h = _hub()
    if not h.ran:
        raise HTTPException(400, "Run the agents first")
    h.send()
    return _hub_view()


@app.post("/api/hub/exchange/accept")
def hub_accept(req: HubAcceptRequest):
    res = _hub().accept(req.request_id)
    if not res["ok"]:
        raise HTTPException(400, res["error"])
    return _hub_view()


app.mount("/static", StaticFiles(directory=str(WEB)), name="static")


@app.get("/")
def index():
    # No caching of the page itself, so a browser always picks up the current script versions.
    return FileResponse(str(WEB / "index.html"), headers={"Cache-Control": "no-store"})
