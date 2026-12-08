"""The Agent Hub: policies, the agents' run, decisions, the truth network, the exchange and the API."""
from datetime import date

import pytest

from mirage.book import load_book
from mirage.config import DATA_DIR, load_json
from mirage.engine import Run
from mirage.hub.hub import Hub
from mirage.hub.policy import ALLOWED, BLOCKED, HELD, PolicyEngine, Proposal
from mirage.writer import TemplateWriter
from mirage.zoominfo.standin import StandInClient


def _engine(**agent):
    a = {"agent_id": "a", "name": "A", "scopes": ["search", "enrich", "email"], "daily_credit_budget": 2,
         "owns_named_accounts": False, **agent}
    b = {"agent_id": "b", "name": "B", "scopes": ["email"], "daily_credit_budget": 0, "owns_named_accounts": True}
    return PolicyEngine({"a": a, "b": b}, [dict(p) for p in load_json("policies.json")["policies"]])


def _email(agent="a", **kw):
    base = dict(person_id="p1", person_name="P", company="Co", state="Verified", contactable=True,
                country="United States", day="2026-12-07")
    base.update(kw)
    return Proposal("x", agent, "email", "Email P", **base)


def test_scope_and_budget():
    e = _engine()
    assert e.check(Proposal("x", "b", "enrich", "verify", credits=1)).verdict == BLOCKED
    assert e.check(Proposal("x", "a", "enrich", "v1", credits=1)).verdict == ALLOWED
    assert e.check(Proposal("x", "a", "enrich", "v2", credits=1)).verdict == ALLOWED
    held = e.check(Proposal("x", "a", "enrich", "v3", credits=1))
    assert held.verdict == HELD and held.policy_id == "budget"
    assert e.check(Proposal("x", "ghost", "email", "e")).verdict == BLOCKED


def test_email_policies_in_order():
    e = _engine()
    assert e.check(_email(contactable=False)).policy_id == "do_not_contact"
    assert e.check(_email(person_id="n1", account_id="A01")).policy_id == "named_accounts"
    assert e.check(_email(person_id="u1", state="Unverified candidate")).policy_id == "verified_only"
    stale = e.check(_email(person_id="s1", state="Stale/Conflict"))
    assert stale.verdict == BLOCKED and stale.policy_id == "verified_only"
    assert e.check(_email(person_id="eu1", country="Germany", contactable=None)).policy_id == "eu_consent"
    assert e.check(_email(person_id="eu2", country="EMEA", contactable=None)).policy_id == "eu_consent"
    assert e.check(_email(person_id="ok1")).verdict == ALLOWED


def test_collision_window():
    e = _engine()
    assert e.check(_email(agent="b", person_id="p9")).verdict == ALLOWED
    hit = e.check(_email(agent="a", person_id="p9", day="2026-12-10"))
    assert hit.verdict == BLOCKED and hit.policy_id == "collision"
    assert e.check(_email(agent="a", person_id="p9", day="2026-12-30")).verdict == ALLOWED  # outside 14 days


@pytest.fixture()
def hub():
    c = StandInClient()
    as_of = date.fromisoformat(c.world["as_of"])
    accounts, contacts = load_book(DATA_DIR / "standin")
    seller = load_json("seller.json")
    run = Run(c, accounts, contacts, seller, load_json("seats.json"), load_json("scoring.json"), budget=9,
              top_k=3, as_of=as_of, writer=TemplateWriter()).execute()
    h = Hub(c, "standin", seller, load_json("seats.json"), load_json("scoring.json"), as_of, accounts)
    h.run_agents(run)
    return h


def _by(h, agent, name):
    return next(p for p in h.proposals if p.agent_id == agent and p.kind == "email" and p.person_name == name)


def test_agents_run_through_policies(hub):
    assert all(p.verdict == ALLOWED for p in hub.proposals if p.agent_id == "review")
    assert _by(hub, "prospecting", "Dana Whitfield").policy_id == "collision"  # the review agent emails her
    assert _by(hub, "prospecting", "Katrin Vogel").policy_id == "named_accounts"
    assert _by(hub, "prospecting", "Marta Lindqvist").verdict == ALLOWED
    assert _by(hub, "prospecting", "Gavin Pryce").verdict == BLOCKED  # enrichment conflicts with the record
    assert _by(hub, "prospecting", "Rosa Ferraro").policy_id == "eu_consent"
    assert _by(hub, "prospecting", "Wim de Graaf").policy_id == "do_not_contact"
    assert hub.ledger.charged_total <= hub.agents["prospecting"]["daily_credit_budget"]
    assert any(c["outcome_code"] == "EMAIL_DOMAIN_MISMATCH" for c in hub.corrections)


def test_policy_toggle_reevaluates(hub):
    assert hub.set_policy("named_accounts", False, None)["ok"]
    assert _by(hub, "prospecting", "Katrin Vogel").policy_id == "verified_only"
    assert _by(hub, "prospecting", "Dana Whitfield").policy_id == "collision"
    assert not hub.set_policy("do_not_contact", False, None)["ok"]  # locked
    hub.set_policy("collision", None, 0)
    assert _by(hub, "prospecting", "Dana Whitfield").policy_id == "verified_only"


def test_send_feeds_truth_network_and_billing(hub):
    hub.send()
    d = hub.to_dict()
    assert d["truth"]["summary"]["submitted"] >= 10
    assert any(r["outcome"] == "BOUNCED" for r in d["truth"]["rows"])
    b = d["billing"]
    assert b["outcome"]["credits"] <= b["today"]["credits"]
    assert all(p["outcome"] for p in d["proposals"] if p["kind"] == "email" and p["verdict"] == ALLOWED)
    assert "@" not in str(d["proposals"])  # no raw emails leave the hub


def test_exchange(hub):
    rq = {r["request_id"]: r for r in hub.requests}
    assert rq["rq-3"]["match"]["fit"] == "Not a fit" and rq["rq-3"]["response"] is None
    assert rq["rq-1"]["response"] and not rq["rq-1"]["revealed"]
    assert not hub.accept("rq-3")["ok"]
    assert hub.accept("rq-1")["ok"] and rq["rq-1"]["revealed"]["company"]


def test_decisions(hub):
    out = hub.decide("Kimberly-Clark")
    d = out["decision"]
    assert d["verdict"] == "Act now" and d["why_now"] and d["committee"]
    assert d["named_account"] and out["under_the_hood"]["calls"] > 1 and out["under_the_hood"]["credits"] == 0
    assert "intent" not in d["next_action"].lower() and "researching" not in d["next_action"].lower()
    amb = hub.decide("Walmart")["decision"]
    assert amb["verdict"] == "Pick a company first" and len(amb["candidates"]) == 2
    picked = hub.decide("Walmart", company_id=amb["candidates"][0]["company_id"])["decision"]
    assert picked["company"]["company_id"] == amb["candidates"][0]["company_id"]
    assert hub.decide("Nonexistent Widgets Ltd")["decision"]["verdict"] == "No match"


def test_hub_api(monkeypatch):
    monkeypatch.setenv("ZOOMINFO_MODE", "standin")
    monkeypatch.setenv("AI_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    from fastapi.testclient import TestClient
    from mirage import server
    server.STATE["hub"] = None
    c = TestClient(server.app)
    assert c.get("/api/hub").json()["ran"] is False
    assert c.post("/api/hub/send").status_code == 400
    out = c.post("/api/hub/run").json()
    assert out["ran"] and out["proposals"]
    assert c.post("/api/hub/decide", json={"name": "Nike"}).json()["decisions"][0]["decision"]["company"]
    assert c.post("/api/hub/decide", json={"name": " "}).status_code == 400
    assert c.post("/api/hub/policy", json={"policy_id": "scope", "enabled": False}).status_code == 400
    assert c.post("/api/hub/send").json()["truth"]["summary"]["submitted"]
    assert c.post("/api/hub/exchange/accept", json={"request_id": "rq-2"}).json()["exchange"][1]["revealed"]
