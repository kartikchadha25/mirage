"""Bet 2, the control plane: every agent action is checked against the customer's policies before it runs.

The checks are plain code, in the order the policies are listed. The first policy that stops an action
decides the verdict: "allowed", "held" (a person or another agent can unblock it) or "blocked".
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, List, Optional

from ..rules import EUROPE

ALLOWED, HELD, BLOCKED = "allowed", "held", "blocked"


@dataclass
class Proposal:
    """One action an agent wants to take."""
    proposal_id: str
    agent_id: str
    kind: str                 # search | enrich | email | respond
    summary: str
    person_id: str = ""
    person_name: str = ""
    company: str = ""
    account_id: str = ""      # set when the company is one of the AE's named accounts
    country: str = ""
    state: str = ""           # the person's verification state
    contactable: Optional[bool] = None
    credits: int = 0
    day: str = ""             # ISO date the action is proposed for
    ref: str = ""             # what it came from: a run action id, an exchange request id
    verdict: str = ""
    policy_id: str = ""
    reason: str = ""


@dataclass
class PolicyEngine:
    agents: Dict[str, Dict]
    policies: List[Dict]
    contacted: Dict[str, Dict] = field(default_factory=dict)   # person_id -> {agent_id, day}
    spent: Dict[str, int] = field(default_factory=dict)         # agent_id -> credits allowed today

    def policy(self, policy_id: str) -> Dict:
        return next((p for p in self.policies if p["policy_id"] == policy_id), {"enabled": False})

    def on(self, policy_id: str) -> bool:
        return bool(self.policy(policy_id).get("enabled"))

    def reset(self) -> None:
        self.contacted, self.spent = {}, {}

    def _verdict(self, p: Proposal, verdict: str, policy_id: str, reason: str) -> Proposal:
        p.verdict, p.policy_id, p.reason = verdict, policy_id, reason
        return p

    def check(self, p: Proposal) -> Proposal:
        agent = self.agents.get(p.agent_id)
        if agent is None:
            return self._verdict(p, BLOCKED, "scope", "Unknown agent: not registered in the hub")
        if p.kind not in agent["scopes"]:
            return self._verdict(p, BLOCKED, "scope", f"{agent['name']} isn't allowed to {p.kind}")
        if p.kind == "enrich":
            budget = agent.get("daily_credit_budget", 0)
            used = self.spent.get(p.agent_id, 0)
            if used + p.credits > budget:
                return self._verdict(p, HELD, "budget",
                                     f"Needs {p.credits} credit; {budget - used} of {budget} left today. The owner can approve more.")
            self.spent[p.agent_id] = used + p.credits
            return self._verdict(p, ALLOWED, "", f"{p.credits} credit, within the daily budget")
        if p.kind != "email":
            return self._verdict(p, ALLOWED, "", "Within the agent's scope")

        if p.contactable is False:
            return self._verdict(p, BLOCKED, "do_not_contact", "This person has opted out of contact")
        if self.on("collision") and p.person_id in self.contacted:
            prior = self.contacted[p.person_id]
            window = int(self.policy("collision").get("window_days", 14))
            if prior["agent_id"] != p.agent_id and _within(prior["day"], p.day, window):
                other = self.agents.get(prior["agent_id"], {}).get("name", prior["agent_id"])
                return self._verdict(p, BLOCKED, "collision",
                                     f"{other} contacted this person on {prior['day']}; window is {window} days")
        if self.on("named_accounts") and p.account_id and not agent.get("owns_named_accounts"):
            return self._verdict(p, HELD, "named_accounts",
                                 f"{p.company} is a named account. Routed to the owner's account review agent.")
        if self.on("verified_only") and p.state == "Stale/Conflict":
            return self._verdict(p, BLOCKED, "verified_only",
                                 "Enrichment conflicts with the record; a correction went back to ZoomInfo")
        if self.on("verified_only") and p.state != "Verified":
            return self._verdict(p, HELD, "verified_only", "Not verified yet: enrich first (1 credit)")
        if self.on("eu_consent") and (p.country in EUROPE or p.country == "EMEA") and p.contactable is None:
            return self._verdict(p, HELD, "eu_consent", "European contact with unknown consent: ask for an intro")
        self.contacted.setdefault(p.person_id, {"agent_id": p.agent_id, "day": p.day})
        return self._verdict(p, ALLOWED, "", "Passed every policy")


def _within(d1: str, d2: str, days: int) -> bool:
    try:
        a, b = date.fromisoformat(d1), date.fromisoformat(d2)
    except ValueError:
        return True
    return abs((b - a).days) < days if days > 0 else False


def today_plus(day: str, n: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()
