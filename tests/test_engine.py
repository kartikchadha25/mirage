"""End-to-end tests of a run on the stand-in data, including the failure cases."""
import json
import re

import pytest

from mirage.models import AMBIGUOUS, BUDGET_HELD, STALE, VERIFIED
from mirage.rules import CONSENT_UNKNOWN


def _actions(run, account_id):
    return {a.action_id: a for a in run.results[account_id].actions}


@pytest.mark.parametrize("budget", [0, 3, 7, 12, 20, 60])
def test_guardrails_hold_at_any_budget(make_run, budget):
    run = make_run(budget=budget)
    m = run.metrics()
    assert m["drafts_on_non_verified_people"] == 0
    assert not m["over_budget"]
    assert run.ledger.charged_total <= budget


def test_top_three_ranked_by_code(make_run):
    run = make_run()
    assert [r.account.name for r in run._top()] == ["Kimberly-Clark", "Fanatics", "Nike"]


def test_champion_moved_failure_case(make_run):
    run = make_run()
    fan, nike = run.results["A02"], run.results["A03"]
    assert fan.single_threaded  # only Devin from the CRM is still there
    assert any(s.kind == "champion_left" for s in fan.signals)
    blocked = [a for a in fan.actions if a.title.startswith("Don't email Elena")]
    assert blocked and blocked[0].blocked_reason.startswith(STALE)
    champion = next(s for s in fan.seats if s.seat_key == "champion")
    assert champion.person.display_name == "Ryan Castellano" and "replaces Elena Brooks" in champion.fit_reason
    # She joined Nike, which is in the book: the signal and the re-engage action live on Nike's card
    assert any(s.kind == "champion_joined" for s in nike.signals)
    reengage = next(a for a in nike.actions if a.person_id == "zi-p-410")
    assert reengage.kind == "approve_credits" and reengage.draft is None
    assert any(c.outcome_code == "CONFIRMED_JOB_CHANGE" for c in run.corrections)
    assert any(d["op"] == "update_contact" and d["contact"] == "Elena Brooks" for d in run.crm_diff)


def test_reengage_after_approval_gets_a_draft(make_run):
    run = make_run()
    before = run.ledger.budget
    assert run.approve_credits("zi-p-410")["state"] == VERIFIED
    assert run.ledger.budget == before + 1
    act = next(a for a in run.results["A03"].actions if a.person_id == "zi-p-410")
    assert act.kind == "outreach" and act.draft is not None
    assert "Fanatics" in act.draft.body and "Nike" in act.draft.body


def test_budget_held_then_approval_reveals_conflict(make_run):
    run = make_run(budget=9)
    _, hannah = run.find_person("zi-p-422")
    assert hannah.state == BUDGET_HELD
    res = run.approve_credits("zi-p-422")
    assert res["state"] == STALE and "doesn't match" in res["reason"]
    assert any(c.outcome_code == "EMAIL_DOMAIN_MISMATCH" for c in run.corrections)
    assert run.metrics()["drafts_on_non_verified_people"] == 0
    run.to_dict()
    assert any(g["item"] == "R6" for g in run.results["A03"].gaps)


def test_ambiguous_account_is_never_enriched_until_picked(make_run):
    run = make_run(budget=60, top_k=5)
    wm = run.results["A04"]
    assert wm.resolution == AMBIGUOUS and wm.rank is None and len(wm.candidates) == 2
    assert wm.actions[0].kind == "pick_company"
    assert not any("Walmart" in c.request for c in run.ledger.calls if c.credits_estimated > 0)


def test_pick_company_runs_the_rest_for_that_account(make_run):
    run = make_run(budget=9)
    assert run.pick_company("A04", "zi-c-304")["ok"]
    wm = run.results["A04"]
    assert wm.rank == 4 and wm.why_now_strength == "strong"
    assert len(wm.seats) == 4
    assert all(s.person.state == BUDGET_HELD for s in wm.seats if s.person)  # budget already spent
    assert not run.pick_company("A04", "zi-c-304")["ok"]  # can't pick twice


def test_division_is_flagged_when_matched_to_the_parent(make_run):
    run = make_run()
    meta = run.results["A05"]
    assert meta.company.name == "Meta Platforms" and "Reality Labs" in meta.scope_note
    assert meta.rank is None
    run.to_dict()
    assert meta.headline.startswith("Not enough signal")
    assert any(g["item"] == "R7" for g in meta.gaps)


def test_weak_signal_accounts_are_not_ranked(make_run):
    run = make_run(top_k=5)
    for name in ("PepsiCo", "The Home Depot", "Ulta Beauty"):
        r = next(r for r in run.results.values() if r.account.name == name)
        assert r.why_now_strength == "weak" and r.rank is None
    unilever = run.results["A08"]
    assert unilever.why_now_strength == "none"  # intent from July is outside the 90-day window


def test_opt_out_blocks_draft(make_run):
    run = make_run(budget=60, top_k=4)
    daniel = next(a for a in run.results["A11"].actions if a.person_id == "zi-p-441")
    assert daniel.blocked_reason == "Opted out of contact" and daniel.draft is None


def test_gated_tools_fall_back_and_run_completes(make_run):
    run = make_run(gated=["search_intent", "find_recommended_contacts"])
    assert any("Search Intent unavailable" in f for f in run.fallbacks)
    assert any("Find Recommended Contacts unavailable" in f for f in run.fallbacks)
    assert sum(1 for c in run.ledger.calls if c.status == "not_in_plan") >= 2
    assert run._top()  # Scoops, job changes and new leaders still rank accounts
    assert run.metrics()["drafts_on_non_verified_people"] == 0


def test_all_change_sources_gated_still_completes(make_run):
    run = make_run(gated=["search_intent", "search_scoops"])
    assert any("leadership search" in f for f in run.fallbacks)


def test_decide_only_allows_outreach_with_draft(make_run):
    run = make_run()
    held = next(a for a in run.results["A03"].actions if a.kind == "approve_credits")
    assert not run.decide(held.action_id, "approved")["ok"]
    out = next(a for a in run.results["A01"].actions if a.kind == "outreach")
    assert run.decide(out.action_id, "approved")["ok"]


def test_close_loop_turns_outcomes_into_records(make_run):
    run = make_run()
    for a in run.results["A01"].actions:
        run.decide(a.action_id, "approved")
    sent = run.close_loop()["sent"]
    assert len(sent) == 4
    codes = {c.outcome_code for c in run.corrections}
    assert "BOUNCED" in codes and "CONFIRMED" in codes
    assert any(f["message"].startswith("[BOUNCED]") for f in run.feedback)
    assert run.close_loop()["sent"] == []  # sending twice does nothing
    assert len(run.to_dict()["sent_action_ids"]) == 4


def test_every_account_gets_a_headline_and_gaps_are_numbered(make_run):
    d = make_run().to_dict()
    assert all(a["headline"] for a in d["accounts"])
    # The headline leads with what happened at the company, then who changed.
    assert d["accounts"][0]["headline"].startswith("Plans two new distribution centers")
    assert all(len(a["headline"]) <= 141 for a in d["accounts"])
    for a in d["accounts"]:
        assert all(g["item"] in {"R1", "R2", "R3", "R4", "R5", "R6", "R7"} for g in a["gaps"])


def test_leader_title_is_shortened_for_the_headline():
    from mirage.engine import _role
    assert _role("Chief Financial Officer & Director, Finance, Aid Beauty") == "Chief Financial Officer"
    assert _role("VP Supply Chain") == "VP Supply Chain"


def test_assistant_suggestions_come_from_this_runs_ranking(make_run):
    d = make_run().to_dict()
    ranked = [a["account"]["name"] for a in d["accounts"] if a["rank"]]
    assert ranked[0] in d["examples"][0]
    assert d["examples"][-1] == "How many credits have we used?"


def test_ambiguous_picker_shows_what_tells_records_apart(make_run):
    d = make_run().to_dict()
    walmart = next(a for a in d["accounts"] if a["resolution"] == "Ambiguous")
    assert all(c["domain"] and c["city"] and c["employees"] for c in walmart["candidates"])


def test_live_mode_shows_first_name_and_last_initial():
    from mirage import privacy
    from mirage.models import Person
    p = Person("x", "A01", "Dana", "Whitfield", "VP")
    try:
        privacy.SHORT_NAMES = True
        assert p.display_name == "Dana W."
    finally:
        privacy.SHORT_NAMES = False
    assert p.display_name == "Dana Whitfield"


def test_standin_run_reports_no_zoominfo_balance(make_run):
    z = make_run().to_dict()["receipt"]["zoominfo_balance"]
    assert z["charged"] is None  # only live responses carry a balance header


def test_european_contact_with_unknown_consent_gets_no_draft(make_run):
    from mirage.models import Person
    from mirage.rules import can_draft
    p = Person("x", "A01", "K", "V", "Director", country="Germany", state=VERIFIED, contactable=None)
    assert can_draft(p) == CONSENT_UNKNOWN
    p.country = "United States"
    assert can_draft(p) is None


def test_no_raw_contact_details_leave_the_engine(make_run):
    run = make_run(budget=60, top_k=5)
    run.approve_credits("zi-p-410")
    blob = json.dumps(run.to_dict(), ensure_ascii=False)
    emails = re.findall(r"[\w.•]+@[\w.-]+", blob)
    assert emails and all("•••" in e for e in emails)
    assert "555-0" not in blob
