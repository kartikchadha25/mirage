"""Stand-in ZoomInfo client backed by a synthetic world (data/standin/world.json).

Every company, person and event in that file is made up. Responses are shaped
like the public GTM API docs so the engine code is the same in both modes.
It also mimics two documented behaviours:
- re-enriching a record already under management costs nothing;
- tools outside the plan fail with "not in plan" (set STANDIN_GATED_TOOLS).
"""
import json
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from ..config import DATA_DIR
from .base import EnrichResult, NotInPlan, PAID_TOOL_COST_PER_RECORD, ZoomInfoClient

WORLD_PATH = DATA_DIR / "standin" / "world.json"


def _norm(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalnum() or ch == " ").strip()


class StandInClient(ZoomInfoClient):
    mode = "standin"

    def __init__(self, world_path: Path = WORLD_PATH, gated_tools: Optional[List[str]] = None):
        self.world = json.loads(Path(world_path).read_text())
        self.gated = set(gated_tools or [])
        self.under_management = set(self.world.get("under_management", []))
        self.companies = {c["id"]: c for c in self.world["companies"]}
        self.people = {p["id"]: p for p in self.world["people"]}
        self.feedback_log: List[Dict] = []

    def _gate(self, tool: str) -> None:
        if tool in self.gated:
            raise NotInPlan(tool, "stand-in configured as gated")

    def _contact_view(self, p: Dict) -> Dict:
        """What search returns without redeem: no email or phone."""
        company = self.companies.get(p["company_id"], {})
        return {
            "id": p["id"], "first_name": p["first_name"], "last_name": p["last_name"],
            "title": p["title"], "department": p["department"], "level": p["level"],
            "company_id": p["company_id"], "company_name": company.get("name", ""),
            "start_date": p.get("start_date", ""), "country": p.get("country", ""),
        }

    # Free tools -------------------------------------------------------------
    def search_companies(self, name: str, domain: str = "") -> List[Dict]:
        self._gate("search_companies")
        q = _norm(name)
        q_tokens = set(q.split())
        out = []
        for c in self.world["companies"]:
            names = [c["name"]] + c.get("aliases", [])
            domain_hit = bool(domain) and domain.lower() == c["domain"].lower()
            name_hit = any(q and (q in _norm(n) or _norm(n) in q) for n in names)
            token_hit = any(q_tokens and q_tokens <= set(_norm(n).split()) for n in names)
            if domain_hit or name_hit or token_hit:
                parent = self.companies.get(c.get("parent_id", ""), {})
                out.append({"id": c["id"], "name": c["name"], "domain": c["domain"],
                            "parent_name": parent.get("name", ""), "country": c.get("country", ""), "city": c.get("city", ""),
                            "employees": c.get("employees"), "industry": c.get("industry", "")})
        return out

    def search_contacts(self, company_id=None, full_name="", departments=None, levels=None,
                        started_after="", countries=None) -> List[Dict]:
        self._gate("search_contacts")
        out = []
        for p in self.world["people"]:
            if p.get("hidden_from_search"):
                continue
            if company_id and p["company_id"] != company_id:
                continue
            if full_name and _norm(f'{p["first_name"]} {p["last_name"]}') != _norm(full_name):
                continue
            if departments and p["department"] not in departments:
                continue
            if levels and p["level"] not in levels:
                continue
            if started_after and (p.get("start_date", "") < started_after):
                continue
            if countries and p.get("country", "") not in countries:
                continue
            out.append(self._contact_view(p))
        return out

    def search_intent(self, company_ids: List[str], topics: List[str]) -> List[Dict]:
        self._gate("search_intent")
        wanted = {t.lower() for t in topics}
        return [dict(i) for i in self.world["intent"]
                if i["company_id"] in company_ids and i["topic"].lower() in wanted]

    def search_scoops(self, company_ids: List[str], since: str, topic_ids: Sequence[str] = ()) -> List[Dict]:
        self._gate("search_scoops")  # stand-in Scoops carry no topic tags, so topic_ids is ignored here
        return [dict(s) for s in self.world["scoops"]
                if s["company_id"] in company_ids and s["date"] >= since]

    def find_recommended_contacts(self, company_id: str) -> List[Dict]:
        self._gate("find_recommended_contacts")
        ids = self.world.get("recommended", {}).get(company_id, [])
        return [self._contact_view(self.people[i]) for i in ids if i in self.people]

    def submit_feedback(self, category: str, message: str) -> Dict:
        self._gate("submit_feedback")
        self.feedback_log.append({"category": category, "message": message})
        return {"status": "accepted (stand-in, not sent to ZoomInfo)"}

    # Paid tools -------------------------------------------------------------
    def _charge(self, tool: str, record_keys: List[str]) -> int:
        cost = PAID_TOOL_COST_PER_RECORD[tool]
        new = [k for k in record_keys if k not in self.under_management]
        self.under_management.update(new)
        return cost * len(new)

    def enrich_company_signals(self, company_ids: List[str]) -> EnrichResult:
        self._gate("enrich_company_signals")
        if len(company_ids) > 10:
            raise ValueError("enrich_company_signals takes at most 10 companies per call")
        sig = self.world.get("company_signals", {})
        results = [{"company_id": cid, "signals": [dict(s) for s in sig.get(cid, [])]}
                   for cid in company_ids if cid in self.companies]
        charged = self._charge("enrich_company_signals", [f"co:{r['company_id']}" for r in results])
        return EnrichResult(results, charged, usage_reported=True)

    def enrich_contacts(self, person_ids: List[str]) -> EnrichResult:
        self._gate("enrich_contacts")
        if len(person_ids) > 10:
            raise ValueError("enrich_contacts takes at most 10 records per call (MCP limit)")
        results = []
        for pid in person_ids:
            p = self.people.get(pid)
            if not p:
                results.append({"id": pid, "match_status": "NO_MATCH"})
                continue
            company = self.companies.get(p["company_id"], {})
            results.append({
                "id": pid,
                "match_status": "FULL_MATCH",
                "email": p.get("email", ""),
                "phone": p.get("phone", ""),
                "company_id": p["company_id"],
                "company_domain": company.get("domain", ""),
                "title": p["title"],
                "last_verified": p.get("last_verified", ""),
                "opt_out": p.get("opt_out"),  # None = unknown on this plan
            })
        charged = self._charge("enrich_contacts",
                               [f"p:{r['id']}" for r in results if r["match_status"] == "FULL_MATCH"])
        return EnrichResult(results, charged, usage_reported=True)

    # Simulated outcomes, used only by step 7 --------------------------------
    def simulated_outcome(self, person_id: str) -> str:
        return self.world.get("outcomes", {}).get(person_id, "DELIVERED")
