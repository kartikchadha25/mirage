"""Unit tests for the deterministic parts: ledger, scoring, verification rules, masking."""
from datetime import date

import pytest

from mirage import rules, scoring
from mirage.config import load_json
from mirage.ledger import BudgetExceeded, CreditLedger
from mirage.models import (ACCOUNT_AMBIGUOUS, ACCOUNT_RESOLVED, ACCOUNT_UNRESOLVED, BUDGET_HELD,
                                SIGNAL_INSUFFICIENT, SIGNAL_VERIFIED, STALE, UNVERIFIED, VERIFIED, Person, Signal)
from mirage.privacy import mask_email, mask_phone

CFG = load_json("scoring.json")
AS_OF = date(2026, 12, 7)


# Ledger ----------------------------------------------------------------------
def test_ledger_refuses_paid_call_that_does_not_fit():
    led = CreditLedger(budget=3, mode="test")
    with led.call("5", "enrich_contacts", "x", estimate=3) as rec:
        rec.credits_charged = 3
    with pytest.raises(BudgetExceeded):
        with led.call("5", "enrich_contacts", "y", estimate=1):
            pass
    assert led.charged_total == 3
    assert led.calls[-1].status == "skipped_budget"


def test_ledger_tracks_estimate_and_charge_separately():
    led = CreditLedger(budget=10, mode="test")
    with led.call("5", "enrich_contacts", "x", estimate=4) as rec:
        rec.credits_charged = 3  # one record already under management
    s = led.summary()
    assert (s["estimated"], s["charged"], s["remaining"]) == (4, 3, 7)


def test_free_calls_never_blocked_at_zero_budget():
    led = CreditLedger(budget=0, mode="test")
    with led.call("2", "search_companies", "x") as rec:
        rec.result_count = 1
    assert led.calls[0].status == "ok"


# Resolution ------------------------------------------------------------------
def test_domain_match_resolves():
    status, best, _ = scoring.resolve("Halverson Freight", "halversonfreight.example",
                                      [{"id": "1", "name": "Halverson Freight", "domain": "halversonfreight.example"}])
    assert status == ACCOUNT_RESOLVED and best.score == 0.98


def test_parent_and_subsidiary_are_ambiguous():
    rows = [{"id": "1", "name": "Pinecrest Group Holdings", "domain": "a.example"},
            {"id": "2", "name": "Pinecrest Group Software", "domain": "b.example", "parent_name": "Pinecrest Group Holdings"}]
    status, best, cands = scoring.resolve("Pinecrest Group", "", rows)
    assert status == ACCOUNT_AMBIGUOUS and best is None and len(cands) == 2


def test_no_candidates_is_not_found():
    assert scoring.resolve("Orchard Systems", "orchard.example", [])[0] == ACCOUNT_UNRESOLVED


# Signals ---------------------------------------------------------------------
def _sig(kind, d, pts):
    return scoring.weigh_signal(Signal(f"s-{kind}-{d}", "A", kind, kind, d), pts, AS_OF, CFG)


def test_signal_outside_window_is_insufficient():
    s = _sig("intent", "2026-08-15", 22)
    assert s.state == SIGNAL_INSUFFICIENT and s.weight == 0


def test_signal_with_no_date_is_insufficient():
    assert _sig("scoop", "", 25).state == SIGNAL_INSUFFICIENT


def test_recency_discounts_weight():
    assert _sig("scoop", "2026-11-30", 25).weight == 25
    assert _sig("scoop", "2026-10-20", 25).weight == 20  # 48 days -> 0.8


def test_one_signal_alone_is_weak_even_if_large():
    score, strength = scoring.why_now([_sig("new_leader", "2026-11-30", 25), _sig("new_leader", "2026-11-29", 25)], CFG)
    assert strength == "weak"  # one kind only
    score, strength = scoring.why_now([_sig("intent", "2026-11-30", 30), _sig("scoop", "2026-11-30", 25)], CFG)
    assert strength == "strong" and score == 55


def test_extra_intent_topics_add_a_little():
    a = _sig("intent", "2026-11-30", 30)
    b = scoring.weigh_signal(Signal("s2", "A", "intent", "x", "2026-11-30"), 22, AS_OF, CFG)
    score, _ = scoring.why_now([a, b], CFG)
    assert score == 30 + CFG["intent"]["extra_topic_points"]


def test_seat_fit_prefers_title_and_department():
    seat = load_json("seats.json")["seats"][1]  # economic buyer
    cfo = {"id": "1", "title": "Chief Financial Officer", "department": "Finance", "level": "C-Level"}
    eng = {"id": "2", "title": "VP Engineering", "department": "Engineering", "level": "VP"}
    assert scoring.seat_fit(cfo, seat, set(), set())[0] > scoring.seat_fit(eng, seat, set(), set())[0]


# Verification rules ------------------------------------------------------------
def _person(**kw):
    base = dict(person_id="p1", account_id="A", first_name="A", last_name="B", title="CFO", company_id="c1")
    base.update(kw)
    return Person(**base)


def _result(**kw):
    base = dict(id="p1", match_status="FULL_MATCH", email="a.b@co.example", phone="+1-555-0100",
                company_id="c1", company_domain="co.example", last_verified="2026-11-01", opt_out=None)
    base.update(kw)
    return base


def test_enriched_person_at_right_company_is_verified_and_masked():
    p = _person()
    assert rules.apply_enrichment(p, _result(), "c1", "co.example") is None
    assert p.state == VERIFIED and p.contactable is None
    assert p.email_masked == "a•••@co.example" and "0100" in p.phone_masked and "555" not in p.phone_masked


def test_email_domain_mismatch_is_stale_and_returns_correction():
    p = _person()
    code = rules.apply_enrichment(p, _result(email="a.b@old.example"), "c1", "co.example")
    assert code == "EMAIL_DOMAIN_MISMATCH" and p.state == STALE
    assert rules.can_draft(p) is not None


def test_different_company_is_stale():
    p = _person()
    assert rules.apply_enrichment(p, _result(company_id="c9"), "c1", "co.example") == "COMPANY_MISMATCH"
    assert p.state == STALE


def test_opt_out_is_verified_but_blocked():
    p = _person()
    rules.apply_enrichment(p, _result(opt_out=True), "c1", "co.example")
    assert p.state == VERIFIED and p.contactable is False
    assert rules.can_draft(p) == "Opted out of contact"


def test_no_match_stays_unverified():
    p = _person()
    rules.apply_enrichment(p, {"match_status": "NO_MATCH"}, "c1", "co.example")
    assert p.state == UNVERIFIED and rules.can_draft(p) is not None


@pytest.mark.parametrize("state", [UNVERIFIED, BUDGET_HELD, STALE, "Ambiguous"])
def test_only_verified_people_get_drafts(state):
    assert rules.can_draft(_person(state=state)) is not None


def test_masks():
    assert mask_email("") == "" and mask_phone("12") == ""
    assert mask_email("jane@x.example") == "j•••@x.example"


def test_known_email_domain_from_crm_is_verified():
    p = _person()
    assert rules.apply_enrichment(p, _result(email="a.b@kcc.example"), "c1", "co.example", ["kcc.example"]) is None
    assert p.state == VERIFIED and "known domain" in p.state_reason


def test_email_subdomain_of_company_domain_is_verified():
    p = _person()
    assert rules.apply_enrichment(p, _result(email="a.b@us.co.example"), "c1", "co.example") is None
    assert p.state == VERIFIED


def test_rest_charge_never_below_estimate_when_header_lags():
    from mirage.zoominfo.rest import RestClient
    c = RestClient.__new__(RestClient)
    c.credits_remaining = 1100.0  # header unchanged after the call: it lags one call
    res = c._result([{"id": "x"}], before=1100.0, estimate=1)
    assert res.credits_charged == 1 and res.usage_reported


def test_no_email_on_file_keeps_seat_fit_and_says_so():
    from mirage import scoring
    seat = {"departments": ["Operations"], "levels": ["VP"], "keywords": ["operations"]}
    base = {"id": "p1", "level": "VP", "department": "Operations", "title": "VP Operations"}
    with_email, _ = scoring.seat_fit({**base, "has_email": True}, seat, set(), set())
    without, why = scoring.seat_fit({**base, "has_email": False}, seat, set(), set())
    assert without == with_email and "no email on file" in why


def _flaky_rest(fail_times):
    """A RestClient whose transport resets the connection `fail_times` times, then answers 200."""
    import requests
    from mirage.zoominfo.rest import RestClient
    c = RestClient("id", "secret", "https://token.example", "https://api.example")
    c._bearer = lambda: "t"
    calls = []

    class Resp:
        status_code, text, headers = 200, "", {}

        @staticmethod
        def json():
            return {"data": []}

    def request(*a, **kw):
        calls.append(1)
        if len(calls) <= fail_times:
            raise requests.ConnectionError("Connection reset by peer")
        return Resp()

    c.session.request = request
    return c, calls


def test_free_call_retries_a_reset_connection(monkeypatch):
    monkeypatch.setattr("mirage.zoominfo.rest.time.sleep", lambda s: None)
    c, calls = _flaky_rest(1)
    assert c._send("search_companies", "POST", "/x") == {"data": []}
    assert len(calls) == 2


def test_paid_call_does_not_retry_a_reset_connection(monkeypatch):
    from mirage.zoominfo.base import ZoomInfoError
    monkeypatch.setattr("mirage.zoominfo.rest.time.sleep", lambda s: None)
    c, calls = _flaky_rest(1)
    with pytest.raises(ZoomInfoError, match="network error"):
        c._send("enrich_contacts", "POST", "/x")
    assert len(calls) == 1
