"""Paid evidence, round 3: does committee coverage hold at mid-market supply chain companies?

Round 2 tested four mid-market companies. Round 3 adds twelve, chosen by ZoomInfo's own Find Similar Companies
tool (MCP) so the sample isn't hand-picked: the 8 closest US peers of Border States with the same employee range
that are distributors (electrical and building products), and 4 same-size peers of Keller Logistics (3PLs).

For each company Mirage resolves the account from its name and website, fills its four committee seats with
free searches, and enriches the people it seated (1 credit per new contact).

Counts only: no names, emails, phones, titles or person IDs are printed or saved.
Usage (spends real credits):
    .venv/bin/python evals/live_evidence_round3.py <max_credits> <out_json outside the repo>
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
SEATS = load_json("seats.json")

# ZoomInfo company IDs from find_similar_companies on 2026-12-06 (see docstring).
DISTRIBUTORS = ["46892268", "8847555", "17090296", "10453807", "9962371", "95420984", "67028133", "31227987"]
THREE_PLS = ["351272141", "21498127", "59313102", "25035660"]


def balance():
    c.search_companies("Target", "target.com")  # free; shows the balance after all earlier charges
    return c.credits_remaining


start = balance()
ev = {"date": str(TODAY), "start_balance": start, "seats_per_account": len(SEATS["seats"])}

accounts, segment, expected_company = [], {}, {}
for i, cid in enumerate(DISTRIBUTORS + THREE_PLS):
    row = c._rows(c._post("x", "companies_search", "CompanySearch", {"companyId": cid}))[0]
    acct = BookAccount(f"R3-{i + 1}", row.get("name", ""), _domain(row.get("website")))
    accounts.append(acct)
    segment[acct.account_id] = "distributor" if cid in DISTRIBUTORS else "3pl"
    expected_company[acct.account_id] = cid

search_has_email = {}
orig = c.search_contacts


def capture(**kw):
    rows = orig(**kw)
    for r in rows or []:
        search_has_email[r["id"]] = r.get("has_email")
    return rows


c.search_contacts = capture
run = Run(c, accounts, [], load_json("seller.json"), SEATS, load_json("scoring.json"),
          budget=0, top_k=len(accounts), as_of=TODAY, writer=TemplateWriter()).execute()
others = [r for r in run.results.values() if r.resolution == ACCOUNT_RESOLVED and not r.rank]
run.step_committee(others)

per_account, seated, expected_employer = {}, [], {}
for aid, r in run.results.items():
    filled = [s for s in (r.seats or []) if s.person and s.person.person_id.isdigit()]
    resolved_id = r.company.company_id if r.company else ""
    per_account[aid] = {"segment": segment[aid], "resolution": r.resolution,
                        "resolved_to_intended_company": resolved_id == expected_company[aid],
                        "seats_filled": len(filled), "seats_total": len(SEATS["seats"]),
                        "seats_empty_labels": [s.label for s in (r.seats or []) if not (s.person and s.person.person_id.isdigit())]}
    for s in filled:
        seated.append(s.person.person_id)
        expected_employer[s.person.person_id] = resolved_id
ev["accounts"] = per_account

plan = len(seated)
print(f"seated {plan} people at {len(accounts)} companies; worst-case credits {plan}")
if plan > MAX:
    sys.exit(f"plan {plan} exceeds the cap {MAX}; nothing spent")

rows, b0 = [], balance()
for i in range(0, len(seated), 10):
    body = c._post("x", "contacts_enrich", "ContactEnrich",
                   {"matchPersonInput": [{"personId": p} for p in seated[i:i + 10]], "outputFields": ENRICH_FIELDS})
    rows += c._rows(body)
    if start - balance() > MAX:
        raise SystemExit("cap reached")
ev["enrich_charge"] = round(b0 - balance(), 2)

a = Counter()
for r in rows:
    pid = str(r["id"])
    em = r.get("email") or ""
    emp = r.get("company") or {}
    a["people"] += 1
    a["email"] += bool(em)
    a["direct_phone"] += bool(r.get("phone"))
    a["mobile"] += bool(r.get("mobilePhone"))
    a["mobile_dnc"] += bool(r.get("mobilePhoneDoNotCall"))
    a["employer_matches_account"] += str(emp.get("id", "")) == expected_employer.get(pid, "")
    a[f"search_hasEmail={search_has_email.get(pid)}_enrich_email={bool(em)}"] += 1
    a[f"personHasMoved={r.get('personHasMoved')}"] += 1
    if em:
        a["email_matches_employer_site"] += _same_org_domain(email_domain(em), [_domain(emp.get("website")).lower()])
ev["enrich_counts"] = dict(a)

by_seg = Counter()
for v in per_account.values():
    by_seg[f"{v['segment']}_accounts"] += 1
    by_seg[f"{v['segment']}_seats_filled"] += v["seats_filled"]
    by_seg[f"{v['segment']}_seats_total"] += v["seats_total"]
    by_seg[f"{v['segment']}_zero_seats"] += v["seats_filled"] == 0
ev["by_segment"] = dict(by_seg)
ev["end_balance"] = balance()
ev["spent_this_round"] = round(start - ev["end_balance"], 2)
ev["flaky_retries"] = c.flaky_retries
json.dump(ev, open(OUT, "w"), indent=1)
print(json.dumps(ev, indent=1))
