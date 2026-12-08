"""The AE's workspace outside the Monday review: Find audiences, one-off verification, saved audiences.

Everything here is held in memory for the session, like runs (ZoomInfo's terms ban automated caching).
Search is free. Verify is one paid enrich call per click, and only after the AE clicks it.
"""
from datetime import date
from typing import Dict, List, Optional

from . import rules, scoring
from .book import load_book
from .ledger import BudgetExceeded, CreditLedger
from .models import ACCOUNT_RESOLVED, Person
from .privacy import person_name
from .zoominfo.base import PAID_TOOL_COST_PER_RECORD, NotInPlan, ZoomInfoClient, ZoomInfoError

CONTACT_COST = PAID_TOOL_COST_PER_RECORD["enrich_contacts"]

# ZoomInfo's contact search filters by country but doesn't return it, so each row carries the region it was found in.
REGIONS: Dict[str, List[str]] = {
    "EMEA": ["United Kingdom", "Germany", "France", "Netherlands", "Belgium", "Italy", "Spain", "Switzerland",
             "Poland", "Sweden", "Ireland", "Denmark", "Austria", "Czech Republic", "Turkey",
             "United Arab Emirates", "Saudi Arabia", "South Africa"],
    "North America": ["United States", "Canada", "Mexico"],
    "APAC": ["Singapore", "Japan", "Australia", "India", "China", "South Korea"],
}
FUNCTIONS = ["Supply Chain", "Operations", "Procurement", "IT"]
LEVELS = ["C-Level", "VP", "Director"]


class Workspace:
    def __init__(self, client: ZoomInfoClient, folder, mode: str):
        self.client, self.mode = client, mode
        self.ledger = CreditLedger(0, mode)  # each Verify click raises it by exactly the cost of that click
        self.accounts, self.contacts = load_book(folder)
        self.companies: Dict[str, Dict] = {}  # account_id -> resolved ZoomInfo company (or ambiguity note)
        self.found: Dict[str, Dict] = {}  # person_id -> last search row
        self.verified: Dict[str, Dict] = {}  # person_id -> verification outcome (masked)
        self.audiences: List[Dict] = []
        self.last_search: Optional[Dict] = None

    # Calls -------------------------------------------------------------------------
    def _free(self, tool: str, request: str, fn):
        with self.ledger.call("Find audiences", tool, request) as rec:
            try:
                out = fn()
            except NotInPlan as e:
                rec.status, rec.note = "not_in_plan", str(e)
                return None
            except ZoomInfoError as e:
                rec.status, rec.note = "error", str(e)
                return None
            rec.result_count = len(out) if isinstance(out, list) else 1
            return out

    def _company_for(self, account_id: str) -> Dict:
        if account_id in self.companies:
            return self.companies[account_id]
        a = next((x for x in self.accounts if x.account_id == account_id), None)
        if not a:
            return {"error": "not in your book"}
        rows = self._free("search_companies", f"resolve {a.name}",
                          lambda: self.client.search_companies(a.name, a.domain)) or []
        status, match, cands = scoring.resolve(a.name, a.domain, rows)
        if status == ACCOUNT_RESOLVED and match:
            out = {"account_id": a.account_id, "company_id": match.company_id, "name": a.name, "domain": match.domain,
                   "email_domains": a.email_domains}
        elif cands:
            out = {"account_id": a.account_id, "name": a.name, "error":
                   f"{len(cands)} companies named {a.name}; pick one in the review first"}
        else:
            out = {"account_id": a.account_id, "name": a.name, "error": "not found in ZoomInfo"}
        self.companies[account_id] = out
        return out

    def find_companies(self, name: str, region: str = "") -> Dict:
        name = (name or "").strip()
        if not name:
            return {"companies": [], "note": "Type a company name"}
        rows = self._free("search_companies", f"companies named {name}",
                          lambda: self.client.search_companies(name)) or []
        countries = set(REGIONS.get(region, []))
        if countries:
            rows = [r for r in rows if r.get("country") in countries]
        rows.sort(key=lambda r: -int(r.get("employees") or 0))
        return {"companies": rows[:10], "total": len(rows)}

    def find_contacts(self, account_ids: List[str], extra_companies: List[Dict], regions: List[str],
                      functions: List[str], levels: List[str]) -> Dict:
        regions = [r for r in regions if r in REGIONS] or ["EMEA", "North America"]
        functions = [f for f in functions if f in FUNCTIONS] or ["Supply Chain"]
        levels = [l for l in levels if l in LEVELS] or ["VP", "Director"]
        targets, notes = [], []
        for aid in account_ids[:6]:
            c = self._company_for(aid)
            if c.get("error"):
                notes.append(f"{c.get('name', aid)}: {c['error']}")
            else:
                targets.append(c)
        for c in extra_companies[:4]:
            if c.get("company_id"):
                targets.append({"company_id": str(c["company_id"]), "name": c.get("name", ""), "domain": c.get("domain", "")})
        in_review = self._review_ids()
        by_id: Dict[str, Dict] = {}  # one row per person; a person found under two region filters keeps both
        for t in targets:
            for region in regions:
                found = self._free("search_contacts",
                                   f"{'/'.join(functions)} {'/'.join(levels)} at {t['name']} in {region}",
                                   lambda: self.client.search_contacts(company_id=t["company_id"], departments=functions,
                                                                       levels=levels, countries=REGIONS[region])) or []
                for x in found:
                    if x["id"] in by_id:
                        if region not in by_id[x["id"]]["regions"]:
                            by_id[x["id"]]["regions"].append(region)
                        continue
                    row = {
                        "person_id": x["id"], "name": person_name(x.get("first_name", ""), x.get("last_name", "")),
                        "first_name": x.get("first_name", ""), "title": x.get("title", ""),
                        "level": x.get("level", ""), "function": x.get("department", ""),
                        "company": t["name"], "company_id": t["company_id"], "company_domain": t.get("domain", ""),
                        "region": region, "regions": [region], "has_email": x.get("has_email"), "accuracy": x.get("accuracy"),
                        "valid_date": x.get("valid_date", ""), "phone_dnc": x.get("phone_dnc", False),
                        "in_review": x["id"] in in_review,
                    }
                    by_id[x["id"]] = row
        for row in by_id.values():
            row["region"] = " + ".join(row["regions"])
            self.found[row["person_id"]] = row
        rows = [self._with_verification(r) for r in by_id.values()]
        overlap = sum(1 for r in rows if len(r["regions"]) > 1)
        self.last_search = {"regions": regions, "functions": functions, "levels": levels,
                            "companies": [t["name"] for t in targets], "count": len(rows), "notes": notes,
                            "region_overlap": overlap}
        return {"rows": rows, "search": self.last_search}

    def verify(self, person_id: str) -> Dict:
        row = self.found.get(person_id)
        if not row:
            return {"ok": False, "error": "Search for this person first"}
        if person_id in self.verified:
            return {"ok": True, "row": self._with_verification(row)}
        self.ledger.raise_budget(CONTACT_COST)  # the AE's click approves exactly this one credit
        p = Person(person_id, "", row["first_name"], "", row["title"], company_id=row["company_id"],
                   company_name=row["company"])
        try:
            with self.ledger.call("Find audiences", "enrich_contacts", f"verify 1 person at {row['company']}",
                                  estimate=CONTACT_COST) as rec:
                try:
                    res = self.client.enrich_contacts([person_id])
                except (NotInPlan, ZoomInfoError) as e:
                    rec.status, rec.note = ("not_in_plan" if isinstance(e, NotInPlan) else "error"), str(e)
                    return {"ok": False, "error": str(e)}
                rec.credits_charged, rec.result_count = res.credits_charged, len(res.results)
                rec.note = "; ".join(res.notes)
                result = next((r for r in res.results if r["id"] == person_id), {"match_status": "NO_MATCH"})
        except BudgetExceeded as e:
            return {"ok": False, "error": str(e)}
        # Same rule as the review: email domains the CRM already knows for this account count as a match.
        known = next((c.get("email_domains", "") for c in self.companies.values()
                      if c.get("company_id") == row["company_id"]), "")
        code = rules.apply_enrichment(p, result, row["company_id"], row.get("company_domain", ""),
                                      [d.strip() for d in known.split(";") if d.strip()])
        p.country = result.get("country", "") or p.country  # the consent rule for Europe needs the country
        can = rules.can_draft(p)
        self.verified[person_id] = {
            "state": p.state, "reason": p.state_reason, "email": p.email_masked, "phone": p.phone_masked,
            "country": result.get("country", ""), "within_eu": result.get("within_eu"),
            "last_verified": p.last_verified, "correction": code,
            "next_step": "Ready to draft" if can is None else can,
        }
        return {"ok": True, "row": self._with_verification(row)}

    def save_audience(self, name: str, person_ids: List[str]) -> Dict:
        people = [self.found[i] for i in person_ids if i in self.found]
        if not people:
            return {"ok": False, "error": "No people to save"}
        aud = {"id": f"aud-{len(self.audiences) + 1}", "name": (name or "Untitled audience").strip()[:80],
               "created": date.today().isoformat(), "count": len(people),
               "regions": sorted({g for p in people for g in p.get("regions", [p["region"]])}), "companies": sorted({p["company"] for p in people}),
               "person_ids": [p["person_id"] for p in people],
               "filters": dict(self.last_search or {})}
        self.audiences.append(aud)
        return {"ok": True, "audience": aud}

    # Views ---------------------------------------------------------------------------
    def _review_ids(self) -> set:
        run = getattr(self, "run", None)
        if not run:
            return set()
        return {s.person.person_id for r in run.results.values() for s in r.seats if s.person}

    def _with_verification(self, row: Dict) -> Dict:
        out = dict(row)
        out["verification"] = self.verified.get(row["person_id"])
        return out

    def to_dict(self) -> Dict:
        return {
            "mode": self.mode,
            "regions": list(REGIONS), "functions": FUNCTIONS, "levels": LEVELS,
            "book": [{"account_id": a.account_id, "name": a.name, "domain": a.domain, "last_touch": a.last_touch}
                     for a in self.accounts],
            "crm_contacts": len(self.contacts),
            "audiences": self.audiences,
            "verified": len(self.verified),
            "receipt": {"summary": self.ledger.summary(),
                        "calls": [c.__dict__ for c in self.ledger.calls]},
            "balance": getattr(self.client, "credits_remaining", None),
        }
