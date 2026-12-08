"""Bet 1, decisions as a product: one call that answers "should we act on this account, with whom, and why".

The prototype builds each decision from real ZoomInfo calls (free ones only: search, Scoops, recommended
contacts), using the same engine as the account review. It also measures what an agent would have had to do
without it: how many calls, how many rows and how much data came back.
"""
import json
import re
import uuid
from datetime import date
from typing import Dict, List, Optional

from ..engine import Run
from ..models import ACCOUNT_AMBIGUOUS, ACCOUNT_RESOLVED, SIGNAL_VERIFIED, BookAccount, to_dict
from ..writer import TemplateWriter

# What the tool would look like on ZoomInfo's MCP server and API.
TOOL_SPEC = {
    "name": "decide_account",
    "description": "Should this seller act on this account now, with whom, and why. Returns a verdict, cited "
                   "ZoomInfo records with dates, the buying committee with confidence, and the next action.",
    "input_schema": {
        "type": "object",
        "properties": {
            "company": {"type": "string", "description": "Company name, domain or ZoomInfo company ID"},
            "seller_context": {"type": "string", "description": "GTM context ID; defaults to the org's own"},
            "max_credits": {"type": "integer", "description": "Most the call may spend verifying people; 0 = free"},
        },
        "required": ["company"],
    },
}


class Meter:
    """Wraps a ZoomInfo client and counts the calls, rows and bytes it returns."""

    def __init__(self, client):
        self._c, self.calls, self.rows, self.bytes = client, 0, 0, 0

    def __getattr__(self, name):
        attr = getattr(self._c, name)
        if not callable(attr) or name.startswith("_") or name == "simulated_outcome":
            return attr

        def wrapped(*a, **kw):
            out = attr(*a, **kw)
            self.calls += 1
            data = getattr(out, "results", out)
            self.rows += len(data) if isinstance(data, list) else 1
            self.bytes += len(json.dumps(data, default=str))
            return out
        return wrapped


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:30] or "company"


def decide(client, name: str, domain: str, seller: Dict, seats_cfg: Dict, scoring_cfg: Dict, as_of: date,
           book_ids: Dict[str, str], company_id: str = "") -> Dict:
    meter = Meter(client)
    raw_before = getattr(client, "bytes_received", None)
    acct = BookAccount(f"D-{_slug(name)}", name.strip(), domain.strip())
    run = Run(meter, [acct], [], seller, seats_cfg, scoring_cfg, budget=0, top_k=1, as_of=as_of,
              writer=TemplateWriter())
    run.execute()
    r = run.results[acct.account_id]
    if company_id and r.resolution == ACCOUNT_AMBIGUOUS:  # the user picked one of the candidates
        run.pick_company(acct.account_id, company_id)
    if r.resolution == ACCOUNT_RESOLVED and not r.seats:  # a decision always says who, even on "Watch"
        run.step_committee([r])
    run._annotate(r)
    decision = _decision(r, as_of)
    decision["named_account"] = book_ids.get(_slug(r.company.name if r.company else name), "")
    body = json.dumps(decision, default=str)
    raw_after = getattr(client, "bytes_received", None)
    if raw_before is not None and raw_after is not None:  # live: count the raw API responses, not our normalized rows
        meter.bytes = raw_after - raw_before
    return {
        "decision": decision,
        "under_the_hood": {
            "calls": meter.calls, "rows": meter.rows, "bytes": meter.bytes,
            "tokens_est": meter.bytes // 4, "decision_bytes": len(body), "decision_tokens_est": len(body) // 4,
            "credits": run.ledger.charged_total,
            "call_log": [{"tool": c.tool, "request": c.request, "status": c.status, "rows": c.result_count}
                         for c in run.ledger.calls],
        },
    }


def _confidence(r, verified: List) -> str:
    kinds = {s.kind for s in verified}
    match = r.company.score if r.company else 0
    if r.why_now_strength == "strong" and len(kinds) >= 2 and match >= 0.8:
        return "high"
    if r.why_now_strength in ("strong", "weak") and match >= 0.6:
        return "medium"
    return "low"


def _decision(r, as_of: date) -> Dict:
    out: Dict = {"decision_id": "dec-" + uuid.uuid4().hex[:6], "as_of": as_of.isoformat(), "company": None,
                 "verdict": "", "confidence": "", "score": round(r.why_now_score), "why_now": [],
                 "committee": [], "next_action": "", "limits": []}
    if r.resolution == ACCOUNT_AMBIGUOUS:
        out["verdict"] = "Pick a company first"
        out["candidates"] = [{"company_id": c.company_id, "name": c.name, "where": c.city or c.country,
                              "employees": c.employees} for c in r.candidates]
        out["next_action"] = "More than one ZoomInfo record matches. Choose one; nothing is spent until then."
        return out
    if r.resolution != ACCOUNT_RESOLVED or not r.company:
        out["verdict"] = "No match"
        out["next_action"] = r.lookup_error or "ZoomInfo has no company record for this name. Try the domain."
        return out
    c = r.company
    out["company"] = {"company_id": c.company_id, "name": c.name, "domain": c.domain, "where": c.city or c.country,
                      "match": round(c.score, 2), "parent": c.parent_name}
    verified = [s for s in r.signals if s.state == SIGNAL_VERIFIED and s.weight > 0]
    verified.sort(key=lambda s: -s.weight)
    out["why_now"] = [{"record_id": s.signal_id, "kind": s.kind, "summary": s.summary, "date": s.date,
                       "source": s.source_tool, "points": round(s.weight)} for s in verified[:5]]
    out["verdict"] = {"strong": "Act now", "weak": "Watch"}.get(r.why_now_strength, "Not now")
    out["confidence"] = _confidence(r, verified)
    for s in r.seats:
        if not s.person:
            out["committee"].append({"seat": s.label, "person": None, "note": "No one found for this seat"})
            continue
        p = s.person
        out["committee"].append({"seat": s.label, "person_id": p.person_id, "person": p.display_name,
                                 "title": p.title, "state": p.state, "fit": round(s.fit_score, 2),
                                 "why": s.fit_reason})
    filled = [x for x in out["committee"] if x.get("person")]
    # The email opens on something the prospect can see (a Scoop, a new leader), never on intent data.
    top = next((s for s in verified if s.kind != "intent"), None)
    if out["verdict"] == "Act now" and filled:
        lead = next((x for x in filled if x["seat"] == "Champion"), filled[0])
        hook = _clip((top.short or top.summary.split(": ", 1)[-1]) if top else "the latest change")
        out["next_action"] = f"Verify {lead['person']} ({lead['seat']}, 1 credit), then open the email on: {hook}"
    elif out["verdict"] == "Watch":
        out["next_action"] = "One kind of signal so far. Watch for a second before spending credits."
    else:
        out["next_action"] = "No dated signal in the last 90 days. Nothing to spend on this week."
    out["limits"] = [g["text"] for g in r.gaps][:4]
    if r.scope_note:
        out["limits"].insert(0, r.scope_note)
    return out


def _clip(text: str, n: int = 110) -> str:
    text = text.strip().rstrip(".")
    first = text.split(". ")[0].split(", while ")[0]
    if len(first) <= n:
        return first + "."
    return first[:n].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def slug(text: str) -> str:
    return _slug(text)
