"""Free live checks behind docs/live-evidence.md: job-change detection, Scoop relevance, account matching.

Uses only free ZoomInfo calls (search and lookup). Prints counts; no names, emails or phones.
Usage: .venv/bin/python evals/live_free_checks.py <out_json outside the repo>
"""
import json
import os
import sys
from collections import Counter
from datetime import date, timedelta

sys.path.insert(0, os.getcwd())
os.environ["ZOOMINFO_MODE"] = "live"
from mirage.config import load_json, load_settings  # noqa: E402
from mirage.engine import _relevant  # noqa: E402
from mirage.zoominfo import make_client  # noqa: E402
from mirage.zoominfo.base import ZoomInfoError  # noqa: E402
from mirage.zoominfo.rest import _domain  # noqa: E402

OUT = sys.argv[1]
c = make_client(load_settings())
TODAY = date.today()
SINCE = (TODAY - timedelta(days=90)).isoformat()
KEYWORDS = [k.lower() for k in load_json("seller.json")["relevance_keywords"]]
ev = {"date": str(TODAY)}

# The 11 accounts that resolved in the live book (ZoomInfo company IDs read from a free search).
BOOK = {"Kimberly-Clark": "kimberly-clark.com", "Fanatics": "fanatics.com", "Nike": "nike.com", "Meta": "meta.com",
        "PepsiCo": "pepsico.com", "Home Depot": "homedepot.com", "Unilever": "unilever.com", "Best Buy": "bestbuy.com",
        "Ulta Beauty": "ulta.com", "Procter & Gamble": "pg.com", "Target": "target.com"}
ids = {}
for name, dom in BOOK.items():
    rows = c._rows(c._post("x", "companies_search", "CompanySearch", {"companyWebsite": dom}))
    if not rows:  # e.g. Fanatics: ZoomInfo's website is fanaticsinc.com, its staff email at fanatics.com
        rows = [r for r in c._rows(c._post("x", "companies_search", "CompanySearch", {"companyName": name}))
                if (r.get("name") or "").lower() == name.lower()][:1]
    ids[name] = str(rows[0]["id"]) if rows else ""
book_ids = {v: k for k, v in ids.items() if v}


def search(attrs, pages=1, size=25):
    rows, total = [], None
    for n in range(1, pages + 1):
        try:
            body = c._post("x", "contacts_search", "ContactSearch", attrs, params={"page[size]": size, "page[number]": n})
        except ZoomInfoError as e:
            return rows, f"error: {str(e)[:160]}"
        total = (body.get("meta") or {}).get("totalResults")
        got = c._rows(body)
        rows += got
        if len(got) < size:
            break
    return rows, total


# 1. Job-change detection ----------------------------------------------------------------------
SENIOR = "VP Level Exec,C Level Exec,Director"
SC = "Supply Chain,Logistics"
jc = {}
moves_into_book = Counter()
for name, cid in ids.items():
    if not cid:
        continue
    past_rows, past_total = search({"companyId": cid, "companyPastOrPresent": "past", "managementLevel": SENIOR,
                                    "jobFunction": SC}, pages=4)
    recent_rows, recent_total = search({"companyId": cid, "companyPastOrPresent": "past", "managementLevel": SENIOR,
                                        "jobFunction": SC, "positionStartDateMin": SINCE}, pages=4)
    now_ids = Counter(str((r.get("company") or {}).get("id", "")) for r in past_rows)
    into_book = {book_ids[x]: n for x, n in now_ids.items() if x in book_ids and x != cid}
    still_here = now_ids.get(cid, 0)
    for k, n in into_book.items():
        moves_into_book[f"{name} -> {k}"] += n
    new_rows, new_total = search({"companyId": cid, "managementLevel": SENIOR, "jobFunction": SC,
                                  "positionStartDateMin": SINCE}, pages=1)
    jc[name] = {"past_senior_supply_chain_total": past_total, "past_rows_read": len(past_rows),
                "past_rows_whose_current_company_is_still_this_one": still_here,
                "left_and_started_new_role_last_90d_total": recent_total,
                "now_at_another_book_account": sum(into_book.values()),
                "new_senior_supply_chain_leaders_last_90d_total": new_total,
                "row_fields": sorted((past_rows[0] if past_rows else {}).keys())}
ev["job_change"] = jc
ev["moves_between_book_accounts"] = dict(moves_into_book)
_, mgmt_total = search({"companyId": ids["Kimberly-Clark"], "underManagement": True}, pages=1)
_, all_total = search({"companyId": ids["Kimberly-Clark"]}, pages=1)
ev["under_management_kc"] = {"with_filter": mgmt_total, "without_filter": all_total,
                             "people_this_org_enriched_at_kc": 4}
print("job change done")

# 2. Scoop relevance (all pages, 90 days) ------------------------------------------------------
sc = {}
all_types = Counter()
for name, cid in ids.items():
    if not cid:
        continue
    rows, n = [], 1
    total = None
    while n <= 8:
        body = c._post("x", "scoops_search", "ScoopSearch", {"companyId": cid, "publishedStartDate": SINCE},
                       params={"page[size]": 25, "page[number]": n})
        total = (body.get("meta") or {}).get("totalResults")
        got = c._rows(body)
        rows += got
        if len(got) < 25:
            break
        n += 1
    kinds = Counter()
    relevant = 0
    relevant_non_job = 0
    for r in rows:
        t = r.get("types") or []
        k = ((t[0].get("type") or t[0].get("name")) if t and isinstance(t[0], dict) else (t[0] if t else "")) or "none"
        kinds[k] += 1
        all_types[k] += 1
        if _relevant(r.get("description", ""), KEYWORDS):
            relevant += 1
            relevant_non_job += k != "Open Position"
    sc[name] = {"total": total, "read": len(rows), "open_position": kinds.get("Open Position", 0),
                "relevant_to_seller": relevant, "relevant_and_not_a_job_posting": relevant_non_job}
ev["scoops"] = sc
ev["scoop_types_all"] = dict(all_types.most_common())
print("scoops done")

# 3. Account matching by name only (how a CRM often holds accounts) ----------------------------
NAMES = {
    "Sysco": "sysco.com", "US Foods": "usfoods.com", "Performance Food Group": "pfgc.com", "C.H. Robinson": "chrobinson.com",
    "XPO": "xpo.com", "GXO Logistics": "gxo.com", "Ryder": "ryder.com", "J.B. Hunt": "jbhunt.com",
    "Schneider National": "schneider.com", "Werner Enterprises": "werner.com", "Fastenal": "fastenal.com",
    "W.W. Grainger": "grainger.com", "MSC Industrial Supply": "mscdirect.com", "Uline": "uline.com",
    "Genuine Parts Company": "genpt.com", "Henry Schein": "henryschein.com", "Owens & Minor": "owens-minor.com",
    "Cardinal Health": "cardinalhealth.com", "McKesson": "mckesson.com", "Medline": "medline.com",
    "Dollar General": "dollargeneral.com", "Dollar Tree": "dollartree.com", "Costco": "costco.com", "Kroger": "kroger.com",
    "Albertsons": "albertsons.com", "Tractor Supply": "tractorsupply.com", "Williams-Sonoma": "williams-sonoma.com",
    "Wayfair": "wayfair.com", "Chewy": "chewy.com", "Columbia Sportswear": "columbia.com", "Lululemon": "lululemon.com",
    "Clorox": "thecloroxcompany.com", "Church & Dwight": "churchdwight.com", "Colgate-Palmolive": "colgatepalmolive.com",
    "General Mills": "generalmills.com", "Hormel Foods": "hormelfoods.com", "Americold": "americold.com",
    "Hub Group": "hubgroup.com", "Saia": "saia.com", "Forward Air": "forwardair.com", "ShipBob": "shipbob.com",
    "Five Below": "fivebelow.com", "Boot Barn": "bootbarn.com", "Floor & Decor": "flooranddecor.com",
    "ArcBest": "arcb.com", "Lineage": "onelineage.com", "Radial": "radial.com", "Ollie's Bargain Outlet": "ollies.us",
    "Academy Sports + Outdoors": "academy.com", "Big Lots": "biglots.com",
}
match = {}
for name, dom in NAMES.items():
    try:
        body = c._post("x", "companies_search", "CompanySearch", {"companyName": name}, params={"page[size]": 25})
        rows = c._rows(body)
        total = (body.get("meta") or {}).get("totalResults")
        doms = [_domain(r.get("website")).lower() for r in rows]
        same_name = sum(1 for r in rows if (r.get("name") or "").strip().lower() == name.lower())
        rank = next((i + 1 for i, d in enumerate(doms) if d == dom or d.endswith("." + dom)), None)
        by_dom = c._rows(c._post("x", "companies_search", "CompanySearch", {"companyWebsite": dom}))
        match[name] = {"name_total": total, "same_name_rows": same_name, "intended_rank_by_name": rank,
                       "domain_hits": len(by_dom),
                       "employees": (by_dom[0].get("employeeCount") if by_dom else None),
                       "match_score_field": any("score" in k.lower() for k in (rows[0] if rows else {}))}
    except ZoomInfoError as e:
        match[name] = {"error": str(e)[:160]}
ev["matching"] = match
ev["flaky_retries"] = c.flaky_retries
json.dump(ev, open(OUT, "w"), indent=1)
print("done")
