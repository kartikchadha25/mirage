"""The Agent Hub: the console a customer's revenue operations leader uses to run every GTM agent through ZoomInfo.

It ties the four bets together for one customer (Meridian Supply):
- decisions (bet 1) from real ZoomInfo calls;
- the control plane (bet 2): each agent's actions checked against Meridian's policies;
- the truth network (bet 3): what agents learn, sent back as corrections;
- the buyer exchange (bet 4): made-up buyer requests matched to Meridian.
Everything is held in memory, like runs.
"""
import hashlib
from datetime import date
from typing import Dict, List, Optional

from .. import rules, scoring
from ..config import load_json
from ..ledger import BudgetExceeded, CreditLedger
from ..models import ACCOUNT_RESOLVED, Person, to_dict
from ..workspace import REGIONS
from ..zoominfo.base import NotInPlan, ZoomInfoError
from . import decisions, exchange, truth
from .policy import ALLOWED, BLOCKED, HELD, PolicyEngine, Proposal

PRICE_PER_DECISION = 0.5  # illustrative, for the outcome-pricing comparison


class Hub:
    def __init__(self, client, mode: str, seller: Dict, seats_cfg: Dict, scoring_cfg: Dict, as_of: date, book):
        self.client, self.mode, self.as_of = client, mode, as_of
        self.seller, self.seats_cfg, self.scoring_cfg = seller, seats_cfg, scoring_cfg
        self.agents = {a["agent_id"]: dict(a) for a in load_json("agents.json")["agents"]}
        self.engine = PolicyEngine(self.agents, [dict(p) for p in load_json("policies.json")["policies"]])
        self.book = book
        self.book_slugs = {decisions.slug(a.name): a.account_id for a in book}
        self.ledger = CreditLedger(0, mode)  # the prospecting agent's calls; budget is raised per allowed enrich
        self.proposals: List[Proposal] = []
        self.people: Dict[str, Person] = {}
        self.corrections: List[Dict] = []
        self.outcomes: Dict[str, str] = {}  # proposal_id -> outcome
        self.decisions: List[Dict] = []
        self.requests = exchange.load_requests(as_of)
        self.review_run = None
        self.ran = False
        self.notes: List[str] = []

    # Running the agents --------------------------------------------------------
    def _add(self, p: Proposal) -> Proposal:
        p.proposal_id = f"pr-{len(self.proposals) + 1}"
        p.day = p.day or self.as_of.isoformat()
        self.proposals.append(self.engine.check(p))
        return p

    def _free(self, tool: str, request: str, fn):
        with self.ledger.call("Prospecting agent", tool, request) as rec:
            try:
                out = fn()
            except (NotInPlan, ZoomInfoError) as e:
                rec.status, rec.note = ("not_in_plan" if isinstance(e, NotInPlan) else "error"), str(e)
                self.notes.append(f"{tool}: {e}")
                return None
            rec.result_count = len(out) if isinstance(out, list) else 1
            return out

    def run_agents(self, review_run) -> None:
        """One pass of every agent. Actions are checked against the policies in the order they are proposed."""
        self.review_run, self.ran = review_run, True
        self.engine.reset()
        self.proposals, self.outcomes = [], {}
        self._review_proposals()
        self._prospecting()
        self._exchange()

    def _review_proposals(self) -> None:
        run = self.review_run
        for r in run._top():
            for a in r.actions:
                if a.kind != "outreach" or a.blocked_reason or not a.draft:
                    continue
                _, p = run.find_person(a.person_id)
                seat = next((s.label for s in r.seats if s.person and s.person.person_id == p.person_id), "")
                self._add(Proposal("", "review", "email", f"Email {p.display_name}{f' ({seat})' if seat else ''}",
                                   person_id=p.person_id, person_name=p.display_name, company=r.account.name,
                                   account_id=r.account.account_id, country=p.country, state=p.state,
                                   contactable=p.contactable, ref=a.action_id))

    def _prospecting(self) -> None:
        agent = self.agents["prospecting"]
        targets = agent.get("targets", {}).get("live" if self.mode == "live" else "standin", [])
        for t in targets:
            rows = self._free("search_companies", f"{t['name']}", lambda: self.client.search_companies(t["name"], t.get("domain", ""))) or []
            status, match, cands = scoring.resolve(t["name"], t.get("domain", ""), rows)
            company = match or (cands[0] if cands else None)
            if not company:
                self.notes.append(f"Prospecting agent: no ZoomInfo record for {t['name']}")
                continue
            account_id = self.book_slugs.get(decisions.slug(t["name"]), "") if t.get("named_account") else ""
            found: List[Dict] = []
            for region in ("North America", "EMEA"):
                got = self._free("search_contacts", f"Supply Chain/Operations VP/Director at {company.name} in {region}",
                                 lambda: self.client.search_contacts(company_id=company.company_id,
                                                                     departments=["Supply Chain", "Operations"],
                                                                     levels=["VP", "Director"],
                                                                     countries=REGIONS[region])) or []
                for x in got:
                    if all(f["id"] != x["id"] for f in found):
                        x = dict(x)
                        x["_region"] = region
                        found.append(x)
            for x in found[: agent.get("per_company", 4)]:
                p = Person(x["id"], account_id, x.get("first_name", ""), x.get("last_name", ""), x.get("title", ""),
                           department=x.get("department", ""), level=x.get("level", ""),
                           company_id=company.company_id, company_name=company.name,
                           country=x.get("country") or ("EMEA" if x["_region"] == "EMEA" else ""))
                existing = self.people.get(p.person_id)
                p = existing or p
                self.people[p.person_id] = p
                if not account_id and p.state != "Verified" and not existing:
                    self._enrich(p, company)
                elif not account_id and existing and existing.state:
                    # a re-run replays the same enrich proposal so the budget check stays in order
                    self._add(Proposal("", "prospecting", "enrich", f"Verify {p.display_name} (1 credit)",
                                       person_id=p.person_id, person_name=p.display_name, company=company.name,
                                       credits=1))
                self._add(Proposal("", "prospecting", "email", f"Email {p.display_name}", person_id=p.person_id,
                                   person_name=p.display_name, company=company.name, account_id=account_id,
                                   country=p.country, state=p.state, contactable=p.contactable))

    def _enrich(self, p: Person, company) -> None:
        prop = self._add(Proposal("", "prospecting", "enrich", f"Verify {p.display_name} (1 credit)",
                                  person_id=p.person_id, person_name=p.display_name, company=company.name, credits=1))
        if prop.verdict != ALLOWED:
            return
        self.ledger.raise_budget(1)
        try:
            with self.ledger.call("Prospecting agent", "enrich_contacts", f"verify 1 person at {company.name}",
                                  estimate=1) as rec:
                try:
                    res = self.client.enrich_contacts([p.person_id])
                except (NotInPlan, ZoomInfoError) as e:
                    rec.status, rec.note = "error", str(e)
                    return
                rec.credits_charged, rec.result_count = res.credits_charged, len(res.results)
                result = next((x for x in res.results if x["id"] == p.person_id), {"match_status": "NO_MATCH"})
        except BudgetExceeded:
            return
        code = rules.apply_enrichment(p, result, company.company_id, company.domain)
        p.country = result.get("country") or p.country
        if code:
            self.corrections.append({
                "correction_id": f"hub-{len(self.corrections) + 1}", "agent": "prospecting", "record_type": "contact",
                "zoominfo_id": p.person_id, "outcome_code": code, "field": "email", "observed_value": p.email_masked,
                "evidence": p.state_reason, "observed_at": self.as_of.isoformat()})

    def _exchange(self) -> None:
        for rq in self.requests:
            m = exchange.match(rq, self.seller)
            rq["match"] = m
            if m["fit"] == "Not a fit":
                rq["status"] = rq["status"] if rq["status"] != "New" else "Passed: not a fit"
                continue
            prop = self._add(Proposal("", "exchange", "respond", f"Answer request {rq['request_id']}",
                                      company=rq["buyer"], ref=rq["request_id"]))
            if prop.verdict == ALLOWED and not rq["response"]:
                rq["response"] = exchange.draft_response(rq, self.seller)
                rq["status"] = "Answered"

    def evaluate(self) -> None:
        """Re-check every proposal after a policy change, in the original order."""
        self.engine.reset()
        for p in self.proposals:
            if p.proposal_id in self.outcomes:  # already sent: it still counts toward collisions
                self.engine.contacted.setdefault(p.person_id, {"agent_id": p.agent_id, "day": p.day})
                continue
            self.engine.check(p)

    def set_policy(self, policy_id: str, enabled: Optional[bool], window_days: Optional[int]) -> Dict:
        pol = next((x for x in self.engine.policies if x["policy_id"] == policy_id), None)
        if pol is None:
            return {"ok": False, "error": "Unknown policy"}
        if pol.get("locked") and enabled is False:
            return {"ok": False, "error": "This policy can't be turned off"}
        if enabled is not None:
            pol["enabled"] = enabled
        if window_days is not None and policy_id == "collision":
            pol["window_days"] = max(0, min(int(window_days), 90))
        self.evaluate()
        return {"ok": True}

    # Sending (simulated) and outcomes -----------------------------------------
    def send(self) -> Dict:
        run, sent = self.review_run, []
        review = [p for p in self.proposals if p.agent_id == "review" and p.kind == "email"
                  and p.verdict == ALLOWED and p.proposal_id not in self.outcomes]
        for p in review:
            run.decide(p.ref, "approved")
        if review:
            done = {x["person"]: x["outcome"] for x in run.close_loop()["sent"]}
            for p in review:
                self.outcomes[p.proposal_id] = done.get(p.person_name, "DELIVERED")
                sent.append(p.proposal_id)
        for p in self.proposals:
            if p.agent_id != "prospecting" or p.kind != "email" or p.verdict != ALLOWED or p.proposal_id in self.outcomes:
                continue
            outcome = (self.client.simulated_outcome(p.person_id) if hasattr(self.client, "simulated_outcome")
                       else ("REPLIED" if int(hashlib.sha1(p.person_id.encode()).hexdigest(), 16) % 3 == 0 else "DELIVERED"))
            self.outcomes[p.proposal_id] = outcome
            sent.append(p.proposal_id)
            code = outcome if outcome in ("BOUNCED", "WRONG_PERSON") else "CONFIRMED"
            self.corrections.append({
                "correction_id": f"hub-{len(self.corrections) + 1}", "agent": "prospecting", "record_type": "contact",
                "zoominfo_id": p.person_id, "outcome_code": code, "field": "email", "observed_value": "",
                "evidence": f"Simulated send: {outcome.lower()}", "observed_at": self.as_of.isoformat()})
        return {"sent": len(sent)}

    def accept(self, request_id: str) -> Dict:
        rq = next((r for r in self.requests if r["request_id"] == request_id), None)
        if not rq or not rq["response"]:
            return {"ok": False, "error": "Answer the request first"}
        rq["revealed"] = rq["reveals_on_accept"]
        rq["status"] = "Buyer accepted: details shared"
        return {"ok": True}

    # Decisions ----------------------------------------------------------------
    def decide(self, name: str, domain: str = "", company_id: str = "") -> Dict:
        out = decisions.decide(self.client, name, domain, self.seller, self.seats_cfg, self.scoring_cfg,
                               self.as_of, self.book_slugs, company_id)
        out["asked"] = {"name": name, "domain": domain}
        self.decisions = [out] + self.decisions[:7]
        return out

    # Views --------------------------------------------------------------------
    def _all_corrections(self) -> List[Dict]:
        out = []
        if self.review_run:
            for c in to_dict(self.review_run.corrections):
                c["agent"] = "review"
                out.append(c)
        return out + self.corrections

    def _agent_stats(self, net: Dict) -> List[Dict]:
        out = []
        for aid, a in self.agents.items():
            props = [p for p in self.proposals if p.agent_id == aid]
            if aid == "review" and self.review_run:
                calls, credits = len(self.review_run.ledger.calls), self.review_run.ledger.charged_total
            elif aid == "prospecting":
                calls, credits = len(self.ledger.calls), self.ledger.charged_total
            else:
                calls, credits = 0, 0
            out.append({**{k: a[k] for k in ("agent_id", "name", "app", "owner", "platform", "purpose", "scopes",
                                              "daily_credit_budget")},
                        "calls": calls, "credits": credits,
                        "proposed": len(props),
                        "allowed": sum(1 for p in props if p.verdict == ALLOWED),
                        "held": sum(1 for p in props if p.verdict == HELD),
                        "blocked": sum(1 for p in props if p.verdict == BLOCKED),
                        "sent": sum(1 for p in props if p.proposal_id in self.outcomes),
                        "corrections": sum(1 for r in net["rows"] if r["agent"] == aid)})
        return out

    def billing(self, agents: List[Dict], net: Dict) -> Dict:
        charged = sum(a["credits"] for a in agents)
        wrong = {r["record_id"] for r in net["rows"] if r["outcome"] in truth.FIX_CODES}
        enriched = set()
        if self.review_run:
            enriched |= {c.zoominfo_id for c in self.review_run.corrections}
        enriched |= {p.person_id for p in self.people.values() if p.state in ("Verified", "Stale/Conflict")}
        refunds = len(wrong & enriched)
        n_dec = len(self.decisions)
        outcome_total = max(0.0, charged - refunds - net["summary"]["credits_back"]) + PRICE_PER_DECISION * n_dec
        accepted = sum(1 for o in self.outcomes.values() if o in ("REPLIED", "DELIVERED"))
        return {
            "today": {"credits": charged, "per_accepted": round(charged / accepted, 2) if accepted else None},
            "outcome": {"credits": round(outcome_total, 1), "refunds": refunds, "credits_back": net["summary"]["credits_back"],
                        "decisions": n_dec, "price_per_decision": PRICE_PER_DECISION,
                        "per_accepted": round(outcome_total / accepted, 2) if accepted else None},
            "accepted_actions": accepted,
            "decision_calls_replaced": sum(d["under_the_hood"]["calls"] for d in self.decisions),
        }

    def to_dict(self) -> Dict:
        net = truth.network(self._all_corrections())
        agents = self._agent_stats(net)
        props = [to_dict(p) for p in self.proposals]
        for p in props:
            p["outcome"] = self.outcomes.get(p["proposal_id"], "")
        return {
            "ran": self.ran, "mode": self.mode, "as_of": self.as_of.isoformat(), "customer": self.seller["company"],
            "agents": agents, "policies": self.engine.policies, "proposals": props,
            "decisions": self.decisions, "tool_spec": decisions.TOOL_SPEC,
            "truth": net, "exchange": self.requests, "billing": self.billing(agents, net),
            "calls": to_dict(self.ledger.calls), "notes": self.notes,
            "review_run": self.review_run.run_id if self.review_run else None,
        }
