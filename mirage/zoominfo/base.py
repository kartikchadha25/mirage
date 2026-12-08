"""The ZoomInfo interface the engine depends on.

Method names follow the MCP tool IDs (search_companies, search_contacts, ...).
Two implementations:
- StandInClient: synthetic data shaped like the public docs, for building and tests.
- RestClient: the real GTM Data API v1 over OAuth client credentials.

The engine never knows which one it has, so going live is a config switch.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence


class ZoomInfoError(Exception):
    pass


class NotInPlan(ZoomInfoError):
    """The tool or field isn't included in the account's plan (or needs an entitlement)."""

    def __init__(self, tool: str, detail: str = ""):
        self.tool = tool
        super().__init__(f"{tool} is not in plan" + (f": {detail}" if detail else ""))


@dataclass
class EnrichResult:
    results: List[Dict]
    credits_charged: int
    usage_reported: bool  # False when the API gave no usage figure and we fell back to the estimate
    notes: List[str] = field(default_factory=list)


# Measured live on 2026-12-06: 1 credit per new record; a repeat the same day is free (docs/live-evidence.md).
PAID_TOOL_COST_PER_RECORD = {
    "enrich_contacts": 1,
    "enrich_company_signals": 1,
}


class ZoomInfoClient:
    mode = "abstract"

    # Free tools
    def search_companies(self, name: str, domain: str = "") -> List[Dict]:
        raise NotImplementedError

    def search_contacts(self, company_id: Optional[str] = None, full_name: str = "",
                        departments: Optional[List[str]] = None, levels: Optional[List[str]] = None,
                        started_after: str = "", countries: Optional[List[str]] = None) -> List[Dict]:
        raise NotImplementedError

    def search_intent(self, company_ids: List[str], topics: List[str]) -> List[Dict]:
        raise NotImplementedError

    def search_scoops(self, company_ids: List[str], since: str, topic_ids: Sequence[str] = ()) -> List[Dict]:
        raise NotImplementedError

    def find_recommended_contacts(self, company_id: str) -> List[Dict]:
        raise NotImplementedError

    def submit_feedback(self, category: str, message: str) -> Dict:
        raise NotImplementedError

    # Paid tools
    def enrich_company_signals(self, company_ids: List[str]) -> EnrichResult:
        raise NotImplementedError

    def enrich_contacts(self, person_ids: List[str]) -> EnrichResult:
        raise NotImplementedError
