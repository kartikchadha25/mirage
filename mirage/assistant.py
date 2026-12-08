"""The GTM assistant: a chat panel over the same run, with ZoomInfo as its tools.

Two modes:
- claude:   Claude with tool use (search contacts, Scoops, intent, enrich). Enriching costs
            credits, so the loop pauses and the rep approves the spend before it runs.
- scripted: no Anthropic key. Code answers a few question shapes (who to contact at an
            account, optionally in a region; why an account ranked; credit spend). The UI
            labels these answers as scripted.

In both modes, code applies the verification rules and decides who can get a draft.
Claude gets names, titles, countries and states. It never gets emails or phone numbers.
"""
import json
import re
from typing import Dict, List, Optional

from . import rules
from .ledger import BudgetExceeded
from .models import ACCOUNT_RESOLVED, STALE, VERIFIED, AccountResult, Person
from .writer import MODEL
from .zoominfo.base import PAID_TOOL_COST_PER_RECORD, NotInPlan, ZoomInfoError

CONTACT_COST = PAID_TOOL_COST_PER_RECORD["enrich_contacts"]
STEP = "Assistant"
SEARCH_DEPARTMENTS = ["Supply Chain", "Operations", "IT"]
SEARCH_LEVELS = ["Director", "VP", "C-Level"]
REGIONS = {
    "europe": sorted(rules.EUROPE), "emea": sorted(rules.EUROPE), "european": sorted(rules.EUROPE),
    "uk": ["United Kingdom"], "britain": ["United Kingdom"], "germany": ["Germany"], "italy": ["Italy"],
    "france": ["France"], "canada": ["Canada"], "mexico": ["Mexico"], "us": ["United States"],
}
EXAMPLES = ["Who runs warehouse automation at Kimberly-Clark in Europe?",
            "Why is Fanatics on this week's list?",
            "Who should I contact at Nike?",
            "How many credits have we used?"]

SYSTEM = """You are the GTM assistant inside {seller}'s in-house sales tool. The user is an enterprise account
executive with a book of named accounts. {seller} sells {product}.

You have this week's account review (get_account) and ZoomInfo tools. Rules:
- State only facts from tool results. If a tool returns nothing, say so.
- Search results are not verified. To verify people (current employer, email, contactability) call
  enrich_contacts. It costs 1 credit per new person, and the rep must approve the spend; the tool tells you
  the outcome after they decide. Ask to verify only the people worth contacting, at most 10.
- The code decides who may be contacted. If a result says a person is held, explain why in plain words.
- Never show or ask for email addresses or phone numbers.
- Keep answers short: a sentence or two, then one line per person (name, title, country, state)."""

TOOLS = [
    {"name": "get_account", "description": "This week's review for one account in the rep's book: match, why-now signals, "
     "buying committee seats with each person's verification state, and held items. No ZoomInfo call; free.",
     "input_schema": {"type": "object", "properties": {"name": {"type": "string", "description": "Account name as the rep says it"}},
                      "required": ["name"]}},
    {"name": "search_contacts", "description": "ZoomInfo Search Contacts (free). Finds people at a company by department, "
     "level and country. Returns names, titles, countries; no contact details and no verification.",
     "input_schema": {"type": "object", "properties": {
         "company_id": {"type": "string"},
         "departments": {"type": "array", "items": {"type": "string"},
                         "description": "e.g. Supply Chain, Operations, IT, Finance, Procurement, Security"},
         "levels": {"type": "array", "items": {"type": "string"}, "description": "C-Level, VP, Director, Manager"},
         "countries": {"type": "array", "items": {"type": "string"}, "description": "Full country names"}},
         "required": ["company_id"]}},
    {"name": "search_scoops", "description": "ZoomInfo Search Scoops (free): recent company events in the last 90 days.",
     "input_schema": {"type": "object", "properties": {"company_id": {"type": "string"}}, "required": ["company_id"]}},
    {"name": "search_intent", "description": "ZoomInfo Search Intent (free): research surges on the seller's topics. "
     "Internal use only; never quote it to a prospect.",
     "input_schema": {"type": "object", "properties": {"company_id": {"type": "string"}}, "required": ["company_id"]}},
    {"name": "enrich_contacts", "description": "ZoomInfo Enrich Contacts (paid, 1 credit per new person, rep approval "
     "required). Verifies people found by search. Returns each person's state: Verified, Stale/Conflict, and so on.",
     "input_schema": {"type": "object", "properties": {
         "company_id": {"type": "string"},
         "person_ids": {"type": "array", "items": {"type": "string"}, "maxItems": 10}},
         "required": ["company_id", "person_ids"]}},
]


def _contactable(p: Person) -> str:
    return {True: "yes", False: "no (opted out)", None: "unknown"}[p.contactable]


class Assistant:
    def __init__(self, run, api_key: str = ""):
        self.run = run
        self.turns: List[Dict] = []
        self.messages: List[Dict] = []  # Claude conversation, kept in memory only
        self._waiting: Optional[Dict] = None
        self._touched: Dict[str, List[Person]] = {}  # turn id -> people the turn looked at
        self.client = None
        if api_key:
            import anthropic
            self._anthropic = anthropic
            self.client = anthropic.Anthropic(api_key=api_key, max_retries=2, timeout=120.0)

    @property
    def mode(self) -> str:
        return "claude" if self.client else "scripted"

    # Shared tool layer ------------------------------------------------------------
    def _trace(self, turn: Dict, tool: str, request: str, cost: str, status: str, count: int = 0, source="ZoomInfo"):
        turn["trace"].append({"source": source, "tool": tool, "request": request, "cost": cost,
                              "status": status, "count": count})

    def _find_account(self, text: str) -> Optional[AccountResult]:
        t = text.lower()
        best = None
        for r in self.run.results.values():
            names = [r.account.name] + ([r.company.name] if r.company else [])
            for n in names:
                n_low = n.lower()
                tokens = [x for x in re.split(r"[^a-z0-9&]+", n_low) if x and x not in ("the", "inc")]
                if n_low in t or (tokens and all(x in t for x in tokens)):
                    if best is None or len(n) > len(best[1]):
                        best = (r, n)
        return best[0] if best else None

    def _account_view(self, r: AccountResult) -> Dict:
        return {
            "account": r.account.name, "resolution": r.resolution,
            "company_id": r.company.company_id if r.company else None,
            "company_name": r.company.name if r.company else None,
            "candidates": [{"company_id": c.company_id, "name": c.name, "country": c.country} for c in r.candidates]
            if r.resolution != ACCOUNT_RESOLVED else [],
            "scope_note": r.scope_note, "rank": r.rank, "why_now_strength": r.why_now_strength,
            "signals": [{"kind": s.kind, "summary": s.summary, "date": s.date} for s in r.signals if s.state == "Verified"],
            "seats": [{"seat": s.label, "person_id": s.person.person_id if s.person else None,
                       "name": s.person.display_name if s.person else None,
                       "title": s.person.title if s.person else None,
                       "state": s.person.state if s.person else "empty",
                       "reason": (s.person.state_reason if s.person else "No one found for this seat")} for s in r.seats],
            "other_people": [{"person_id": p.person_id, "name": p.display_name, "title": p.title, "country": p.country,
                              "state": p.state, "reason": p.state_reason,
                              "draft_allowed": rules.can_draft(p) is None} for p in r.extra_people],
        }

    def _account_for_company(self, company_id: str) -> Optional[AccountResult]:
        return next((r for r in self.run.results.values() if r.company and r.company.company_id == company_id), None)

    def _search_contacts(self, turn: Dict, r: AccountResult, departments=None, levels=None, countries=None) -> List[Dict]:
        cid = r.company.company_id
        where = f" in {', '.join(countries)}" if countries and len(countries) < 4 else (" in Europe" if countries else "")
        req = f"{r.account.name}: {'/'.join(departments or ['any'])}, {'/'.join(levels or ['any level'])}{where}"
        rows = self.run._free(STEP, "search_contacts", req,
                              lambda: self.run.client.search_contacts(company_id=cid, departments=departments,
                                                                      levels=levels, countries=countries))
        self._trace(turn, "search_contacts", req, "free", "ok" if rows is not None else "unavailable", len(rows or []))
        return rows or []

    def _people_from_rows(self, r: AccountResult, rows: List[Dict]) -> List[Person]:
        out = []
        for row in rows:
            known = self.run._people.get(row["id"])
            p = self.run._person(row, r)
            if not known:
                p.found_by = "assistant"
            out.append(p)
        return out

    def _enrich(self, turn: Dict, r: AccountResult, people: List[Person]) -> List[Person]:
        """Runs after the rep approves. Same verification rules as the review."""
        queue = [p for p in people if p.state != VERIFIED][:10]
        if not queue:
            return people
        self.run.ledger.raise_budget(len(queue) * CONTACT_COST)
        before = self.run.ledger.charged_total
        self.run.timeline.append(f"Rep approved up to {len(queue)} credits in the assistant to verify people at {r.account.name}.")
        self.run._enrich_people(r, queue, step=STEP)
        charged = self.run.ledger.charged_total - before
        self._trace(turn, "enrich_contacts", f"{len(queue)} people at {r.account.name}",
                    f"{charged} credit{'s' if charged != 1 else ''}", "ok", len(queue))
        in_seats = {s.person.person_id for s in r.seats if s.person}
        for p in queue:
            if p.person_id not in in_seats and p not in r.extra_people:
                r.extra_people.append(p)
        draftable = [p for p in queue if rules.can_draft(p) is None]
        if draftable:
            self.run._write(r, only=draftable)
        self.run._build_actions(r)
        return people

    def _person_view(self, p: Person) -> Dict:
        return {"person_id": p.person_id, "name": p.display_name, "title": p.title, "country": p.country,
                "state": p.state, "reason": p.state_reason, "contactable": _contactable(p),
                "draft_ready": rules.can_draft(p) is None and any(
                    a.person_id == p.person_id and a.draft for a in self.run.results[p.account_id].actions)}

    def _gaps(self, turn: Dict, people: List[Person]) -> None:
        gaps = []
        if any(p.state == VERIFIED and p.contactable is None and p.country in rules.EUROPE for p in people):
            gaps.append({"text": "No consent basis returned for European contacts", "item": "R6"})
        if any(p.state == STALE and "domain" in p.state_reason for p in people):
            gaps.append({"text": "A record looked current but the email is at a past employer", "item": "R6"})
        if turn.get("pending") or any(t["tool"] == "enrich_contacts" for t in turn["trace"]):
            gaps.append({"text": "No cost preview from ZoomInfo: the estimate is ours", "item": "R3"})
        if any(t["tool"] == "search_contacts" and t["count"] for t in turn["trace"]):
            gaps.append({"text": "Search doesn't say which records are current before you pay to enrich", "item": "R6"})
        turn["gaps"] = gaps

    # Public API -------------------------------------------------------------------
    def ask(self, question: str) -> Dict:
        question = (question or "").strip()[:500]
        if self._waiting:  # a new question cancels an unanswered approval
            self.decide(self._waiting["turn"]["id"], approve=False, silent=True)
        turn = {"id": f"t{len(self.turns) + 1}", "question": question, "answer": "", "trace": [],
                "pending": None, "gaps": [], "mode": self.mode, "note": "", "people": []}
        self.turns.append(turn)
        if not question:
            turn["answer"] = "Ask about an account in your book."
            return turn
        if self.client:
            last = self.messages[-1] if self.messages else None
            if last and last["role"] == "user" and isinstance(last["content"], list):
                last["content"].append({"type": "text", "text": question})  # after a cancelled approval
            else:
                self.messages.append({"role": "user", "content": question})
            self._claude_loop(turn)
            if not turn["pending"]:
                self._gaps(turn, self._touched.get(turn["id"], []))
        else:
            self._scripted(turn)
        return turn

    def decide(self, turn_id: str, approve: bool, silent: bool = False) -> Dict:
        w = self._waiting
        if not w or w["turn"]["id"] != turn_id:
            return {"ok": False, "error": "Nothing waiting for approval"}
        self._waiting = None
        turn = w["turn"]
        turn["pending"]["status"] = "approved" if approve else "declined"
        r, people = w["account"], w["people"]
        if approve:
            self._enrich(turn, r, people)
        if w.get("tool_use_id"):  # Claude: hand the result back and let it finish the answer
            if approve:
                content = json.dumps({"people": [self._person_view(p) for p in people]})
            else:
                content = "The rep declined to spend credits. Answer with what search alone shows."
            w["results"].append({"type": "tool_result", "tool_use_id": w["tool_use_id"], "content": content})
            self.messages.append({"role": "user", "content": w["results"]})
            if not silent:
                self._claude_loop(turn)
        else:
            turn["answer"] = self._scripted_after(r, people, approve)
        turn["people"] = [self._person_view(p) for p in people]
        self._gaps(turn, people)
        return {"ok": True}

    # Scripted mode ----------------------------------------------------------------
    def _scripted(self, turn: Dict) -> None:
        q = turn["question"].lower()
        words = set(re.split(r"[^a-z]+", q))
        r = self._find_account(q)
        if any(w in words for w in ("credit", "credits", "budget", "spend", "spent")):
            s = self.run.ledger.summary()
            turn["answer"] = (f"This run has charged {s['charged']} of {s['budget']} credits across {s['paid_calls']} paid "
                              f"calls. {s['calls'] - s['paid_calls']} calls were free searches.")
            return
        if not r:
            turn["answer"] = ("I can't tell which account you mean. In scripted mode I answer questions like: "
                              + " / ".join(EXAMPLES[:3]))
            return
        self._trace(turn, "get_account", r.account.name, "free", "ok", 1, source="This week's review")
        if r.resolution != ACCOUNT_RESOLVED:
            if r.candidates:
                turn["answer"] = (f"{r.account.name} matches {len(r.candidates)} companies in ZoomInfo: "
                                  + "; ".join(f"{c.name} ({c.country or c.domain})" for c in r.candidates)
                                  + ". Pick one on the account card first.")
            else:
                turn["answer"] = f"{r.account.name} isn't in ZoomInfo, so I have nothing on it."
            return
        if "why" in words:
            sigs = [s for s in r.signals if s.state == "Verified"]
            lead = (f"{r.account.name} is #{r.rank} this week." if r.rank else
                    f"{r.account.name} isn't in this week's top {self.run.top_k} ({r.why_now_strength} signal).")
            turn["answer"] = lead + (" Signals: " + "; ".join(s.short or s.summary for s in sigs) + "." if sigs else " No recent signals.")
            if r.scope_note:
                turn["answer"] += " " + r.scope_note
            return
        countries = next((REGIONS[w] for w in words if w in REGIONS), None)
        if countries:
            region = "Europe" if len(countries) > 3 else ", ".join(countries)
            rows = self._search_contacts(turn, r, SEARCH_DEPARTMENTS, SEARCH_LEVELS, countries)
            people = self._people_from_rows(r, rows)
            if not people:
                turn["answer"] = f"ZoomInfo search found no supply chain, operations or IT leaders at {r.account.name} in {region}."
                return
            to_verify = [p for p in people if p.state != VERIFIED][:10]
            lines = [f"{p.display_name}, {p.title} ({p.country})" for p in people]
            turn["answer"] = (f"ZoomInfo search found {len(people)} {'person' if len(people) == 1 else 'people'} at "
                              f"{r.account.name} in {region}:\n" + "\n".join("• " + x for x in lines) + "\n"
                              "Search doesn't show whether these records are current or whether they can be contacted.")
            if to_verify:
                self._ask_approval(turn, r, people, to_verify)
            turn["people"] = [self._person_view(p) for p in people]
            self._gaps(turn, people)
            return
        # Default: the buying committee from the review
        lines = []
        for s in r.seats:
            p = s.person
            lines.append(f"{s.label}: " + (f"{p.display_name}, {p.title} ({p.state})" if p else "nobody found"))
        for p in r.extra_people:
            lines.append(f"Also: {p.display_name}, {p.title} ({p.state})")
        turn["answer"] = (f"{r.account.name} buying committee from this week's review. " + " · ".join(lines) + "."
                          if lines else f"{r.account.name} isn't in this week's top accounts, so there's no committee yet. "
                          f"Ask for people in a region, for example 'Who should I contact at {r.account.name} in Europe?'")

    def _ask_approval(self, turn: Dict, r: AccountResult, people: List[Person], to_verify: List[Person],
                      tool_use_id: str = "", results: Optional[List] = None) -> None:
        turn["pending"] = {"credits": len(to_verify) * CONTACT_COST, "people": [p.display_name for p in to_verify],
                           "account": r.account.name, "status": "waiting"}
        self._waiting = {"turn": turn, "account": r, "people": people, "tool_use_id": tool_use_id,
                         "results": results or []}

    def _scripted_after(self, r: AccountResult, people: List[Person], approved: bool) -> str:
        if not approved:
            return "Not verified. The names above are search results only, so there are no drafts."
        lines = []
        for p in people:
            block = rules.can_draft(p)
            if block is None:
                lines.append(f"{p.display_name} ({p.country}): verified. Draft ready on the {r.account.name} card.")
            elif block == rules.CONSENT_UNKNOWN:
                lines.append(f"{p.display_name} ({p.country}): verified, but consent status is unknown, so ask for an intro instead of emailing.")
            elif p.contactable is False:
                lines.append(f"{p.display_name}: opted out of contact.")
            else:
                lines.append(f"{p.display_name} ({p.country}): held. {p.state_reason}.")
        ok = sum(1 for p in people if p.state == VERIFIED)
        return f"Verified {ok} of {len(people)}:\n" + "\n".join("• " + x for x in lines)

    # Claude mode ------------------------------------------------------------------
    def _exec_tool(self, turn: Dict, name: str, args: Dict) -> Dict:
        if name == "get_account":
            r = self._find_account(args.get("name", ""))
            self._trace(turn, "get_account", args.get("name", ""), "free", "ok" if r else "not found", 1 if r else 0,
                        source="This week's review")
            return self._account_view(r) if r else {"error": "No account by that name in the rep's book"}
        r = self._account_for_company(args.get("company_id", ""))
        if not r:
            return {"error": "Unknown company_id. Call get_account first."}
        if name == "search_contacts":
            rows = self._search_contacts(turn, r, args.get("departments"), args.get("levels"), args.get("countries"))
            people = self._people_from_rows(r, rows)
            self._touched.setdefault(turn["id"], []).extend(people)
            return {"people": [{"person_id": p.person_id, "name": p.display_name, "title": p.title,
                                "department": p.department, "level": p.level, "country": p.country,
                                "state": p.state} for p in people]}
        if name in ("search_scoops", "search_intent"):
            cid = r.company.company_id
            fn = ((lambda: self.run.client.search_scoops([cid], self.run.since)) if name == "search_scoops"
                  else (lambda: self.run.client.search_intent([cid], self.run.seller["intent_topics"])))
            rows = self.run._free(STEP, name, r.account.name, fn)
            self._trace(turn, name, r.account.name, "free", "ok" if rows is not None else "unavailable", len(rows or []))
            return {"results": rows or [], "note": "" if rows is not None else "Not in plan or unavailable"}
        return {"error": f"Unknown tool {name}"}

    def _claude_loop(self, turn: Dict) -> None:
        a = self._anthropic
        system = SYSTEM.format(seller=self.run.seller["company"], product=self.run.seller["product"])
        for _ in range(8):
            try:
                resp = self.client.beta.messages.create(
                    model=MODEL, max_tokens=4000, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                    output_config={"effort": "medium"}, system=system, tools=TOOLS, messages=self.messages)
            except (a.APIStatusError, a.APIConnectionError) as e:
                self.messages = []  # start the Claude conversation over rather than resend a broken one
                turn["note"] = f"AI model unavailable ({type(e).__name__}); answered in scripted mode."
                turn["mode"] = "scripted"
                self._scripted(turn)
                return
            self.messages.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason == "refusal":
                turn["answer"] = "The AI model declined to answer this one."
                return
            if resp.stop_reason != "tool_use":
                turn["answer"] = "".join(b.text for b in resp.content if b.type == "text").strip()
                if resp.stop_reason == "max_tokens":
                    turn["note"] = "Answer was cut off."
                return
            results, pending = [], None
            for b in resp.content:
                if b.type != "tool_use":
                    continue
                if b.name == "enrich_contacts" and pending is None:
                    pending = b
                    continue
                if b.name == "enrich_contacts":
                    out = {"error": "One enrichment request at a time."}
                else:
                    try:
                        out = self._exec_tool(turn, b.name, dict(b.input))
                    except (NotInPlan, ZoomInfoError, BudgetExceeded) as e:
                        out = {"error": str(e)}
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": json.dumps(out)})
            if pending is not None:
                r = self._account_for_company(pending.input.get("company_id", ""))
                ids = list(pending.input.get("person_ids", []))[:10]
                people = [self.run._people[i] for i in ids if i in self.run._people]
                if not r or not people:
                    results.append({"type": "tool_result", "tool_use_id": pending.id, "is_error": True,
                                    "content": "Unknown company or people. Search first."})
                else:
                    to_verify = [p for p in people if p.state != VERIFIED]
                    if to_verify:
                        self._ask_approval(turn, r, people, to_verify, tool_use_id=pending.id, results=results)
                        turn["answer"] = (f"Verifying {len(to_verify)} {'person' if len(to_verify) == 1 else 'people'} at "
                                          f"{r.account.name} costs up to {len(to_verify) * CONTACT_COST} credits.")
                        turn["people"] = [self._person_view(p) for p in people]
                        self._gaps(turn, people)
                        return
                    results.append({"type": "tool_result", "tool_use_id": pending.id,
                                    "content": json.dumps({"people": [self._person_view(p) for p in people]})})
            self.messages.append({"role": "user", "content": results})
        turn["answer"] = turn["answer"] or "I stopped after 8 steps without an answer."

    def to_dict(self) -> List[Dict]:
        return [dict(t) for t in self.turns]

    def info(self) -> Dict:
        return {"mode": self.mode, "examples": EXAMPLES}
