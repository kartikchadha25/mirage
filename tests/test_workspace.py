"""Find audiences: free search by region, one paid credit per Verify click, nothing enriched without a click."""
from mirage.config import DATA_DIR
from mirage.workspace import Workspace
from mirage.zoominfo.standin import StandInClient


def _ws():
    return Workspace(StandInClient(), DATA_DIR / "standin", "standin")


def test_search_is_free_and_labels_each_row_with_its_region():
    ws = _ws()
    out = ws.find_contacts(["A01", "A02"], [], ["EMEA", "North America"], ["Supply Chain", "Operations"],
                           ["VP", "Director", "C-Level"])
    assert out["rows"], "expected people at Kimberly-Clark or Fanatics"
    assert all(r["regions"] and r["region"] for r in out["rows"])
    assert ws.ledger.summary()["charged"] == 0
    assert all(c.credits_estimated == 0 for c in ws.ledger.calls)


def test_ambiguous_account_is_skipped_with_a_reason():
    ws = _ws()
    out = ws.find_contacts(["A04"], [], ["North America"], ["Supply Chain"], ["VP"])
    assert out["rows"] == []
    assert any("Walmart" in n for n in out["search"]["notes"])


def test_verify_spends_exactly_one_credit_per_click_and_masks_contact_details():
    ws = _ws()
    rows = ws.find_contacts(["A01"], [], ["EMEA", "North America"], ["Supply Chain", "Operations"],
                            ["VP", "Director", "C-Level"])["rows"]
    pid = rows[0]["person_id"]
    res = ws.verify(pid)
    assert res["ok"]
    v = res["row"]["verification"]
    assert "•" in v["email"] or not v["email"]
    assert ws.ledger.summary()["charged"] == 1
    ws.verify(pid)  # a second click on the same person costs nothing
    assert ws.ledger.summary()["charged"] == 1


def test_verify_needs_a_search_first():
    assert _ws().verify("zi-p-405")["ok"] is False


def test_person_found_under_two_regions_is_one_row():
    ws = _ws()
    ws.client.world["people"][0]["country"] = "Germany"
    out = ws.find_contacts(["A01"], [], ["EMEA", "North America"], ["Supply Chain", "Operations"],
                           ["VP", "Director", "C-Level"])
    ids = [r["person_id"] for r in out["rows"]]
    assert len(ids) == len(set(ids))


def test_saved_audience_keeps_people_and_regions():
    ws = _ws()
    rows = ws.find_contacts(["A01"], [], ["EMEA"], ["Supply Chain"], ["Director"])["rows"]
    aud = ws.save_audience("EMEA supply chain", [r["person_id"] for r in rows])["audience"]
    assert aud["count"] == len(rows) and aud["regions"] == ["EMEA"]
    assert ws.save_audience("empty", [])["ok"] is False


def test_verify_accepts_email_domains_the_crm_knows_like_the_review_does():
    # Live, Kimberly-Clark people have kcc.com emails while ZoomInfo's domain is kimberly-clark.com.
    from mirage.zoominfo.base import EnrichResult
    ws = _ws()
    row = ws.find_contacts(["A01"], [], ["EMEA", "North America"], ["Supply Chain", "Operations"],
                           ["VP", "Director", "C-Level"])["rows"][0]
    ws.companies["A01"]["email_domains"] = "alt-example.com"
    ws.client.enrich_contacts = lambda ids: EnrichResult(
        [{"id": ids[0], "match_status": "FULL_MATCH", "email": "pat@alt-example.com",
          "company_id": row["company_id"], "company_domain": row["company_domain"]}], 1, usage_reported=True)
    v = ws.verify(row["person_id"])["row"]["verification"]
    assert v["state"] == "Verified", v["reason"]
    assert v["correction"] is None


def test_verify_holds_a_european_contact_with_unknown_consent_like_the_review_does():
    from mirage import rules
    from mirage.zoominfo.base import EnrichResult
    ws = _ws()
    row = ws.find_contacts(["A01"], [], ["EMEA", "North America"], ["Supply Chain", "Operations"],
                           ["VP", "Director", "C-Level"])["rows"][0]
    ws.client.enrich_contacts = lambda ids: EnrichResult(
        [{"id": ids[0], "match_status": "FULL_MATCH", "email": f"pat@{row['company_domain']}",
          "company_id": row["company_id"], "company_domain": row["company_domain"],
          "country": "United Kingdom", "opt_out": None}], 1, usage_reported=True)
    v = ws.verify(row["person_id"])["row"]["verification"]
    assert v["state"] == "Verified"
    assert v["next_step"] == rules.CONSENT_UNKNOWN
