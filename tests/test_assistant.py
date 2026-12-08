"""The assistant in scripted mode (no Claude key) and with a fake Claude client."""
from types import SimpleNamespace

from mirage.assistant import Assistant
from mirage.models import STALE, VERIFIED


def _assistant(make_run, budget=9):
    run = make_run(budget=budget)
    run.assistant = Assistant(run)
    return run, run.assistant


def test_region_question_searches_then_waits_for_approval(make_run):
    run, a = _assistant(make_run)
    charged = run.ledger.charged_total
    t = a.ask("Who runs warehouse automation at Kimberly-Clark in Europe?")
    assert [x["tool"] for x in t["trace"]] == ["get_account", "search_contacts"]
    assert t["pending"]["credits"] == 3 and t["pending"]["status"] == "waiting"
    assert run.ledger.charged_total == charged  # nothing paid before approval


def test_approval_verifies_and_applies_the_rules(make_run):
    run, a = _assistant(make_run)
    t = a.ask("Who runs warehouse automation at Kimberly-Clark in Europe?")
    assert a.decide(t["id"], approve=True)["ok"]
    states = {p["name"]: (p["state"], p["draft_ready"]) for p in t["people"]}
    assert states["Oliver Grant"] == (VERIFIED, True)
    assert states["Katrin Vogel"] == (VERIFIED, False)  # consent unknown in Germany: intro, no email
    assert states["Sofia Marchetti"][0] == STALE  # email at a past employer
    items = {g["item"] for g in t["gaps"]}
    assert {"R3", "R6"} <= items
    assert run.metrics()["drafts_on_non_verified_people"] == 0
    kc = run.results["A01"]
    assert any(x.person_id == "zi-p-406" and x.draft for x in kc.actions)


def test_decline_spends_nothing(make_run):
    run, a = _assistant(make_run)
    charged = run.ledger.charged_total
    t = a.ask("Who should I contact at Kimberly-Clark in Europe?")
    a.decide(t["id"], approve=False)
    assert run.ledger.charged_total == charged and t["pending"]["status"] == "declined"


def test_ambiguous_and_unknown_accounts(make_run):
    _, a = _assistant(make_run)
    assert "Pick one" in a.ask("Who is at Walmart?")["answer"]
    assert "can't tell which account" in a.ask("Who should I call?")["answer"]


def test_why_and_credits(make_run):
    _, a = _assistant(make_run)
    assert "#2" in a.ask("Why is Fanatics on the list?")["answer"]
    assert "credits" in a.ask("How many credits have we used?")["answer"]


def _fake_claude_assistant(run, responses):
    a = Assistant(run)
    import anthropic
    a._anthropic = anthropic
    it = iter(responses)
    a.client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: next(it))))
    return a


def _block(**kw):
    return SimpleNamespace(**kw)


def test_claude_mode_pauses_on_enrich_and_finishes_after_approval(make_run):
    run = make_run()
    responses = [
        SimpleNamespace(stop_reason="tool_use", content=[
            _block(type="tool_use", id="u1", name="get_account", input={"name": "Kimberly-Clark"})]),
        SimpleNamespace(stop_reason="tool_use", content=[
            _block(type="tool_use", id="u2", name="search_contacts",
                   input={"company_id": "zi-c-301", "countries": ["United Kingdom"]})]),
        SimpleNamespace(stop_reason="tool_use", content=[
            _block(type="tool_use", id="u3", name="enrich_contacts",
                   input={"company_id": "zi-c-301", "person_ids": ["zi-p-406"]})]),
        SimpleNamespace(stop_reason="end_turn", content=[_block(type="text", text="Oliver Grant is verified.")]),
    ]
    a = _fake_claude_assistant(run, responses)
    run.assistant = a
    t = a.ask("Who runs DC automation at Kimberly-Clark in the UK?")
    assert t["pending"] and t["pending"]["credits"] == 1
    a.decide(t["id"], approve=True)
    assert t["answer"] == "Oliver Grant is verified."
    assert run.find_person("zi-p-406")[1].state == VERIFIED
    tool_results = [m for m in a.messages if m["role"] == "user" and isinstance(m["content"], list)]
    assert all("@" not in str(m["content"]) for m in tool_results)  # no emails go to Claude


def test_claude_error_falls_back_to_scripted(make_run):
    run = make_run()
    import anthropic

    def boom(**kw):
        raise anthropic.APIConnectionError(request=None)
    a = Assistant(run)
    a._anthropic = anthropic
    a.client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=boom)))
    t = a.ask("Why is Nike on the list?")
    assert t["mode"] == "scripted" and "unavailable" in t["note"] and "#3" in t["answer"]
