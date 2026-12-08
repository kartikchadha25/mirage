"""Paid evidence, round 2: does the accuracy score mean anything, and does coverage hold at mid-market companies?

A. People at the 11 book accounts, chosen by ZoomInfo's own accuracy-score filter in three bands (not by Mirage's
   seat scoring), plus people that free search says have no email.
B. Mirage's four-seat committee at four mid-market logistics and distribution companies.

Counts only: no names, emails, phones, titles or person IDs are printed or saved.
Usage (spends real credits; get approval first):
    .venv/bin/python evals/live_evidence_round2.py <max_credits> <out_json outside the repo>
"""
import json
import os
import sys
from collections import Counter
from datetime import date

sys.path.insert(0, os.getcwd())
os.environ["ZOOMINFO_MODE"] = "live"
from mirage.config import load_json, load_settings  # noqa: E402
from mirage.engine import Run  # noqa: E402
from mirage.models import ACCOUNT_RESOLVED, BookAccount  # noqa: E402
from mirage.privacy import email_domain  # noqa: E402
from mirage.rules import _same_org_domain  # noqa: E402
from mirage.writer import TemplateWriter  # noqa: E402
from mirage.zoominfo import make_client  # noqa: E402
from mirage.zoominfo.rest import ENRICH_FIELDS, _domain  # noqa: E402

MAX, OUT = int(sys.argv[1]), sys.argv[2]
TODAY = date.today()
c = make_client(load_settings())
ev = {"date": str(TODAY)}


def balance():
    c.search_companies("Target", "target.com")  # free; shows the balance after all earlier charges
    return c.credits_remaining


start = balance()
ev["start_balance"] = start


def enrich(ids):
    """Enrich in batches of 10; return rows and the exact charge read from a free call afterwards."""
    rows, b0 = [], balance()
    for i in range(0, len(ids), 10):
        body = c._post("x", "contacts_enrich", "ContactEnrich",
                       {"matchPersonInput": [{"personId": p} for p in ids[i:i + 10]], "outputFields": ENRICH_FIELDS})
        rows += c._rows(body)
        if start - balance() > MAX:
            raise SystemExit("cap reached")
    return rows, round(b0 - balance(), 2)


def days(d):
    try:
        return (TODAY - date.fromisoformat(str(d)[:10])).days
    except Exception:  # noqa: BLE001
        return None


def med(xs):
    xs = sorted(x for x in xs if x is not None)
    return {"n": len(xs), "median": xs[len(xs) // 2], "min": xs[0], "max": xs[-1]} if xs else {"n": 0}


def summarize(rows, search_by_id, expected=None):
    a = Counter()
    valid, upd = [], []
    for r in rows:
        s = search_by_id.get(str(r["id"]), {})
        em = r.get("email") or ""
        a["people"] += 1
        a["email"] += bool(em)
        a["direct_phone"] += bool(r.get("phone"))
        a["mobile"] += bool(r.get("mobilePhone"))
        a["mobile_dnc"] += bool(r.get("mobilePhoneDoNotCall"))
        a["within_eu"] += bool(r.get("withinEu"))
        a[f"personHasMoved={r.get('personHasMoved')}"] += 1
        a[f"search_hasEmail={s.get('hasEmail')}_enrich_email={bool(em)}"] += 1
        emp = r.get("company") or {}
        if expected:
            a["employer_matches"] += str(emp.get("id", "")) == expected.get(str(r["id"]), "")
        if em:
            a["email_matches_employer_site"] += _same_org_domain(email_domain(em), [_domain(emp.get("website")).lower()])
        valid.append(days(r.get("validDate")))
        upd.append(days(r.get("lastUpdatedDate")))
    return {"counts": dict(a), "valid_date_age_days": med(valid), "last_updated_age_days": med(upd)}


# A. Accuracy bands at the 11 book accounts ---------------------------------------------------------
BOOK = ["kimberly-clark.com", "nike.com", "meta.com", "pepsico.com", "homedepot.com", "unilever.com", "bestbuy.com",
        "ulta.com", "pg.com", "target.com"]
ids = [str(c._rows(c._post("x", "companies_search", "CompanySearch", {"companyWebsite": d}))[0]["id"]) for d in BOOK]
BANDS = {"70-84": ("70", "84"), "85-89": ("85", "89"), "90-99": ("90", "99")}
picked, no_email, search_by_id, band_of = [], [], {}, {}
for band, (lo, hi) in BANDS.items():
    per_co = Counter()
    for page in (1, 2, 3):
        body = c._post("x", "contacts_search", "ContactSearch",
                       {"companyId": ",".join(ids), "managementLevel": "Director,VP Level Exec",
                        "contactAccuracyScoreMin": lo, "contactAccuracyScoreMax": hi},
                       params={"page[size]": 25, "page[number]": page})
        ev.setdefault("band_totals", {})[band] = (body.get("meta") or {}).get("totalResults")
        for r in c._rows(body):
            pid = str(r["id"])
            search_by_id[pid] = r
            cid = str((r.get("company") or {}).get("id", ""))
            if r.get("hasEmail") is False and len(no_email) < 8 and pid not in band_of:
                no_email.append(pid)
                band_of[pid] = band
            elif sum(1 for p in picked if band_of.get(p) == band) < 8 and per_co[cid] < 2 and pid not in band_of:
                picked.append(pid)  # at most 2 per company per band, so one account can't dominate
                band_of[pid] = band
                per_co[cid] += 1
ids_a = picked + no_email
print(f"A: {len(picked)} people across bands + {len(no_email)} with hasEmail=false")
if len(ids_a) + 16 > MAX:
    sys.exit("plan exceeds the cap; nothing spent")
rows_a, charge_a = enrich(ids_a)
ev["A_charge"] = charge_a
ev["A_by_band"] = {b: summarize([r for r in rows_a if band_of.get(str(r["id"])) == b and str(r["id"]) in picked],
                                search_by_id) for b in BANDS}
ev["A_no_email_group"] = summarize([r for r in rows_a if str(r["id"]) in no_email], search_by_id)
print("A done, charged", charge_a)

# B. Mid-market committees --------------------------------------------------------------------------
MID = [BookAccount("M1", "Holman Logistics", "holmanusa.com"), BookAccount("M2", "Keller Logistics Group", "kellerlogistics.com"),
       BookAccount("M3", "Border States", "borderstates.com"), BookAccount("M4", "Animal Supply", "animalsupply.com")]
mid_search = {}
orig = c.search_contacts


def capture(**kw):
    rows = orig(**kw)
    for r in rows or []:
        mid_search[r["id"]] = {"hasEmail": r.get("has_email")}
    return rows


c.search_contacts = capture
run = Run(c, MID, [], load_json("seller.json"), load_json("seats.json"), load_json("scoring.json"),
          budget=0, top_k=4, as_of=TODAY, writer=TemplateWriter()).execute()
others = [r for r in run.results.values() if r.resolution == ACCOUNT_RESOLVED and not r.rank]
run.step_committee(others)
seated, expected = [], {}
ev["B_accounts"] = {}
for r in run.results.values():
    filled = [s for s in (r.seats or []) if s.person and s.person.person_id.isdigit()]
    ev["B_accounts"][r.account.name] = {"resolution": r.resolution, "seats_filled": len(filled),
                                        "seats_total": len(load_json("seats.json")["seats"])}
    for s in filled:
        seated.append(s.person.person_id)
        expected[s.person.person_id] = r.company.company_id
rows_b, charge_b = enrich(seated) if seated else ([], 0)
ev["B_charge"] = charge_b
ev["B_summary"] = summarize(rows_b, mid_search, expected)
ev["end_balance"] = balance()
ev["spent_this_round"] = round(start - ev["end_balance"], 2)
ev["flaky_retries"] = c.flaky_retries
json.dump(ev, open(OUT, "w"), indent=1)
print(json.dumps(ev, indent=1))
