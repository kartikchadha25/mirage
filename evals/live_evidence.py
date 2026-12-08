"""Paid evidence run behind docs/live-evidence.md and zoominfo-improvements.md.

Prints and saves aggregates only: no names, emails, phones, titles or person IDs leave memory.
Usage (spends real credits; get approval first):
    .venv/bin/python evals/live_evidence.py <max_credits> <out_json outside the repo>
The script stops before any paid call if its worst-case plan exceeds max_credits, and after any call that pushes spend past it.
"""
import json
import os
import sys
import time
from collections import Counter
from datetime import date

sys.path.insert(0, os.getcwd())
os.environ["ZOOMINFO_MODE"] = "live"
from mirage.book import load_book  # noqa: E402
from mirage.config import DATA_DIR, load_json, load_settings  # noqa: E402
from mirage.engine import Run  # noqa: E402
from mirage.privacy import email_domain  # noqa: E402
from mirage.rules import _same_org_domain  # noqa: E402
from mirage.writer import TemplateWriter  # noqa: E402
from mirage.zoominfo import make_client  # noqa: E402
from mirage.zoominfo.rest import ENRICH_FIELDS, PATHS  # noqa: E402

MAX = int(sys.argv[1])
OUT = sys.argv[2]
TODAY = date.today()
client = make_client(load_settings())
ev = {"date": str(TODAY), "calls": []}

# Record every search row by id (memory only) and response size/latency per call.
search_rows = {}
orig_send = client._send


def send(tool, method, path, **kw):
    t0 = time.time()
    body = orig_send(tool, method, path, **kw)
    ev["calls"].append({"tool": tool, "path": path, "ms": int((time.time() - t0) * 1000),
                        "bytes": len(json.dumps(body)), "rows": len(body.get("data") or []) if isinstance(body, dict) else 0})
    return body


client._send = send
orig_search = client.search_contacts


def search_contacts(**kw):
    rows = orig_search(**kw)
    for r in rows or []:
        search_rows[r["id"]] = r
    return rows


client.search_contacts = search_contacts


def balance():
    client.search_companies("Target", "target.com")  # free; its header shows the balance after all prior charges
    return client.credits_remaining


# 1. Free review of all 12 accounts to seat committees -----------------------------------------
accounts, contacts = load_book(DATA_DIR / "live")
run = Run(client, accounts, contacts, load_json("seller.json"), load_json("seats.json"), load_json("scoring.json"),
          budget=0, top_k=12, as_of=TODAY, writer=TemplateWriter()).execute()
from mirage.models import ACCOUNT_RESOLVED  # noqa: E402
others = [r for r in run.results.values() if r.resolution == ACCOUNT_RESOLVED and not r.rank]
run.step_committee(others)  # seat committees at every resolved account, not just the ranked ones
seated = []  # (account name, company id, website, person)
for r in run.results.values():
    if not r.company:
        continue
    for s in (r.seats or []):
        if s.person and s.person.person_id.isdigit():
            seated.append((r.account.name, r.company.company_id, r.company.domain, s.person, s.label))
companies = sorted({(a, cid, dom) for a, cid, dom, _, _ in seated}, key=lambda x: x[0])
plan = len(seated) + len(companies) + 3
print(f"accounts with a company: {len(companies)}; seated people: {len(seated)}; worst-case credits {plan}")
if plan > MAX:
    sys.exit(f"plan {plan} exceeds approved {MAX}; stopping before any paid call")

start = balance()
ev["start_balance"] = start
print("start balance", start)
spent_by_step = {}


def guard():
    b = balance()
    if start - b > MAX:
        raise SystemExit(f"spend {start - b} passed the cap {MAX}")
    return b


# 2. Contact enrich, one batch per account --------------------------------------------------------
enriched = {}  # person_id -> enrich row (memory only)
per_account_charge = {}
by_account = {}
for a, cid, dom, p, label in seated:
    by_account.setdefault((a, cid, dom), []).append((p, label))
for (a, cid, dom), people in by_account.items():
    b0 = client.credits_remaining if client.credits_remaining is not None else guard()
    body = client._post("enrich_contacts", "contacts_enrich", "ContactEnrich",
                        {"matchPersonInput": [{"personId": p.person_id} for p, _ in people], "outputFields": ENRICH_FIELDS})
    for row in client._rows(body):
        enriched[str(row["id"])] = row
    b1 = guard()
    per_account_charge[a] = {"people": len(people), "charged": round(b0 - b1, 2)}
    print(f"  enrich {a}: {len(people)} people, charged {round(b0 - b1, 2)}")
spent_by_step["contact_enrich"] = sum(x["charged"] for x in per_account_charge.values())

# 3. Re-enrich one account immediately ------------------------------------------------------------
(a, cid, dom), people = next(iter(by_account.items()))
b0 = client.credits_remaining
client._post("enrich_contacts", "contacts_enrich", "ContactEnrich",
             {"matchPersonInput": [{"personId": p.person_id} for p, _ in people], "outputFields": ENRICH_FIELDS})
b1 = guard()
ev["re_enrich"] = {"people": len(people), "charged": round(b0 - b1, 2)}
print("re-enrich", ev["re_enrich"])

# 4. Company enrich for domainList --------------------------------------------------------------
domain_lists = {}
b0 = client.credits_remaining
try:
    body = client._send("enrich_company", "POST", "/data/v1/companies/enrich", json={"data": {
        "type": "CompanyEnrich", "attributes": {"matchCompanyInput": [{"companyId": int(cid)} for _, cid, _ in companies],
                                                "outputFields": ["id", "name", "website", "domainList"]}}})
    for row in client._rows(body):
        dl = row.get("domainList") or []
        domain_lists[str(row.get("id") or row.get("_meta", {}).get("input", {}).get("companyId"))] = [
            str(d.get("domain") if isinstance(d, dict) else d).lower() for d in dl]
    b1 = guard()
    ev["company_enrich"] = {"companies": len(companies), "returned": len(domain_lists), "charged": round(b0 - b1, 2),
                            "domains_per_company": sorted(len(v) for v in domain_lists.values())}
except Exception as e:  # noqa: BLE001
    ev["company_enrich"] = {"error": str(e)[:300]}
print("company enrich", ev["company_enrich"])

# 5. Scoops enrich on 3 companies -----------------------------------------------------------------
b0 = client.credits_remaining
try:
    top3 = [cid for _, cid, _ in companies][:3]
    res = client.enrich_company_signals(top3)
    b1 = guard()
    ev["scoops_enrich"] = {"companies": 3, "rows": sum(len(x["signals"]) for x in res.results), "charged": round(b0 - b1, 2)}
except Exception as e:  # noqa: BLE001
    ev["scoops_enrich"] = {"error": str(e)[:300]}
print("scoops enrich", ev["scoops_enrich"])
ev["end_balance"] = guard()

# 6. Aggregates -----------------------------------------------------------------------------------
def days(d):
    try:
        return (TODAY - date.fromisoformat(str(d)[:10])).days
    except Exception:  # noqa: BLE001
        return None


agg = Counter()
moved_values = Counter()
mismatch_domains = Counter()
acc_email, acc_noemail, valid_age, upd_age = [], [], [], []
confusion = Counter()
for a, cid, dom, p, label in seated:
    row = enriched.get(p.person_id)
    s = search_rows.get(p.person_id, {})
    agg["seated"] += 1
    if not row:
        agg["no_enrich_row"] += 1
        continue
    status = row.get("_meta", {}).get("matchStatus") or row.get("matchStatus") or "?"
    agg[f"match_{status}"] += 1
    em = row.get("email") or ""
    has = bool(em)
    agg["email"] += has
    agg["phone_direct"] += bool(row.get("phone"))
    agg["phone_mobile"] += bool(row.get("mobilePhone"))
    agg["direct_dnc"] += bool(row.get("directPhoneDoNotCall"))
    agg["mobile_dnc"] += bool(row.get("mobilePhoneDoNotCall"))
    agg["within_eu"] += bool(row.get("withinEu"))
    agg["notice_provided"] += bool(row.get("noticeProvidedDate"))
    moved_values[str(row.get("personHasMoved"))] += 1
    agg["start_date"] += bool(row.get("positionStartDate"))
    emp = row.get("company") or {}
    agg["company_id_matches"] += str(emp.get("id", "")) == str(cid)
    agg["employer_website_equals_resolved_domain"] += _same_org_domain((emp.get("website") or "").lower().replace("www.", ""), [dom])
    pred = s.get("has_email")
    confusion[f"search_hasEmail={pred} enrich_email={has}"] += 1
    acc = s.get("accuracy") or row.get("contactAccuracyScore")
    if isinstance(acc, (int, float)):
        (acc_email if has else acc_noemail).append(acc)
    if s.get("title") and row.get("jobTitle") and s["title"].strip().lower() != row["jobTitle"].strip().lower():
        agg["title_differs_search_vs_enrich"] += 1
    if has:
        ed = email_domain(em)
        site = (dom or "").lower()
        if _same_org_domain(ed, [site]):
            agg["email_domain_matches_website"] += 1
        else:
            agg["email_domain_differs_from_website"] += 1
            in_list = _same_org_domain(ed, domain_lists.get(str(cid), []))
            agg["differs_but_in_company_domainList" if in_list else "differs_and_not_in_domainList"] += 1
            mismatch_domains[(a, ed, in_list)] += 1  # company email domains, not personal data
    va, ua = days(row.get("validDate")), days(row.get("lastUpdatedDate"))
    if va is not None:
        valid_age.append(va)
    if ua is not None:
        upd_age.append(ua)


def q(xs):
    xs = sorted(xs)
    return {"n": len(xs), "min": xs[0], "median": xs[len(xs) // 2], "max": xs[-1]} if xs else {"n": 0}


ev["aggregates"] = dict(agg)
ev["personHasMoved_values"] = dict(moved_values)
ev["email_domain_mismatches"] = [list(k) + [v] for k, v in mismatch_domains.items()]
ev["domainList_keys"] = sorted(domain_lists.keys())
ev["resolved_company_ids"] = sorted({cid for _, cid, _ in companies})
ev["hasEmail_vs_enrich"] = dict(confusion)
ev["accuracy_when_email"] = q(acc_email)
ev["accuracy_when_no_email"] = q(acc_noemail)
ev["valid_date_age_days"] = q(valid_age)
ev["last_updated_age_days"] = q(upd_age)
ev["per_account_charge"] = per_account_charge
ev["spent_total"] = round(start - ev["end_balance"], 2)
size = {}
for c in ev["calls"]:
    k = c["path"].split("/v1/")[-1]
    size.setdefault(k, []).append(c)
ev["by_endpoint"] = {k: {"calls": len(v), "median_ms": sorted(x["ms"] for x in v)[len(v) // 2],
                         "median_tokens_est": sorted(x["bytes"] for x in v)[len(v) // 2] // 4,
                         "median_rows": sorted(x["rows"] for x in v)[len(v) // 2]} for k, v in size.items()}
ev["flaky_retries"] = client.flaky_retries
del ev["calls"]
json.dump(ev, open(OUT, "w"), indent=1)
print(json.dumps(ev, indent=1))
