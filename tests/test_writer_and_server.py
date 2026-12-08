"""Writer validation, the Claude fallbacks (with a fake client, no network), and the API."""
from types import SimpleNamespace

from fastapi.testclient import TestClient

from mirage.models import AccountResult, BookAccount, Person, Signal, VERIFIED
from mirage.writer import ClaudeWriter, TemplateWriter, validate

EVIDENCE = [Signal("e1", "A", "scoop", "Scoop (funding): Raised a $10M round", "2026-11-30", 25),
            Signal("e2", "A", "intent", "Intent surge on FinOps (score 88)", "2026-11-30", 30)]
PEOPLE = [Person("p1", "A", "Sam", "Lee", "CFO", state=VERIFIED)]
ACCOUNT = AccountResult(BookAccount("A", "Acme Example"))
SELLER = {"company": "Meridian Supply", "product": "a supply chain automation platform"}


def test_validate_drops_unknown_citations_and_people():
    raw = {"why_now": "x", "why_now_evidence_ids": ["e1"], "drafts": [
        {"person_id": "p1", "subject": "s", "body": "b", "evidence_ids": ["e9"]},
        {"person_id": "p2", "subject": "s", "body": "b", "evidence_ids": ["e1"]},
        {"person_id": "p1", "subject": "s", "body": "b", "evidence_ids": ["e1"]}]}
    out = validate(raw, EVIDENCE, PEOPLE, "claude")
    assert len(out["drafts"]) == 1 and out["drafts"][0].cited_evidence_ids == ["e1"]
    assert len(out["notes"]) == 2


def test_template_never_quotes_intent_to_a_prospect():
    out = TemplateWriter().write(SELLER, ACCOUNT, EVIDENCE, PEOPLE, {"p1": "Economic Buyer"})
    body = out["drafts"][0].body
    assert "intent" not in body.lower() and "finops" not in body.lower()
    assert out["drafts"][0].cited_evidence_ids == ["e1"]


def _fake_claude(stop_reason="end_turn", text='{"why_now":"w","why_now_evidence_ids":["e1"],"drafts":[]}'):
    w = ClaudeWriter.__new__(ClaudeWriter)
    import anthropic
    w._anthropic, w.fallback = anthropic, TemplateWriter()
    resp = SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)])
    w.client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: resp)))
    return w


def test_claude_refusal_falls_back_to_template():
    out = _fake_claude(stop_reason="refusal").write(SELLER, ACCOUNT, EVIDENCE, PEOPLE, {"p1": "Economic Buyer"})
    assert out["writer"] == "template" and "declined" in out["notes"][0]


def test_claude_bad_json_falls_back():
    out = _fake_claude(text="not json").write(SELLER, ACCOUNT, EVIDENCE, PEOPLE, {"p1": "Economic Buyer"})
    assert out["writer"] == "template"


def test_claude_output_is_validated():
    text = '{"why_now":"w","why_now_evidence_ids":["e1"],"drafts":[{"person_id":"p1","subject":"s","body":"b","evidence_ids":["zzz"]}]}'
    out = _fake_claude(text=text).write(SELLER, ACCOUNT, EVIDENCE, PEOPLE, {"p1": "Economic Buyer"})
    assert out["writer"] == "claude" and out["drafts"] == [] and out["notes"]


def test_api_round_trip(monkeypatch):
    monkeypatch.setenv("ZOOMINFO_MODE", "standin")
    monkeypatch.setenv("AI_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    from mirage import server
    client = TestClient(server.app)
    assert client.get("/api/config").json()["mode"] == "standin"
    run = client.post("/api/runs", json={"budget": 9, "top_k": 3}).json()
    rid = run["run_id"]
    assert run["metrics"]["drafts_on_non_verified_people"] == 0
    out = next(a for acc in run["accounts"] for a in acc["actions"] if a["kind"] == "outreach")
    assert client.post(f"/api/runs/{rid}/decide", json={"action_id": out["action_id"], "decision": "approved"}).status_code == 200
    assert client.post(f"/api/runs/{rid}/decide", json={"action_id": "nope", "decision": "approved"}).status_code == 400
    assert client.post(f"/api/runs/{rid}/approve-credits", json={"person_id": "zi-p-422"}).status_code == 200
    assert client.post(f"/api/runs/{rid}/pick-company", json={"account_id": "A04", "company_id": "zi-c-304"}).status_code == 200
    asked = client.post(f"/api/runs/{rid}/ask", json={"question": "Who runs logistics at Kimberly-Clark in Europe?"}).json()
    turn = asked["chat"][-1]
    assert turn["pending"]["status"] == "waiting"
    assert client.post(f"/api/runs/{rid}/ask/decide", json={"turn_id": turn["id"], "approve": True}).status_code == 200
    closed = client.post(f"/api/runs/{rid}/close-loop").json()
    assert closed["last_sent"]
    assert client.get("/api/runs/unknown").status_code == 404
