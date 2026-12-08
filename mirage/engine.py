"""The Mirage run: seven steps from the rep's book to approved actions and corrections.

1 Plan      cost preview and budget, before any call
2 Resolve   accounts -> ZoomInfo companies (match score); CRM contacts -> still there or left
3 Detect    intent, Scoops, new leaders, champion moves -> "why now" score (code)
4 Committee four seats for the top accounts, from CRM first, then free search
5 Enrich    paid, within budget, in seat priority order; the rest become Budget-Held
6 Decide    code applies the verification rules; Claude writes only for Verified people
7 Close     rep decisions, simulated outcomes -> correction records, CRM diff, feedback payloads

Nothing from ZoomInfo is written to disk. A run lives in memory only.
"""
import uuid
from datetime import date, timedelta
from typing import Callable, Dict, List, Optional

from . import rules, scoring
from .privacy import person_name
from .ledger import BudgetExceeded, CreditLedger
from .models import (ACCOUNT_AMBIGUOUS, ACCOUNT_LOOKUP_FAILED, ACCOUNT_RESOLVED, AMBIGUOUS, BUDGET_HELD, SIGNAL_VERIFIED,
                     STALE, UNVERIFIED, VERIFIED, AccountResult, Action, BookAccount, BookContact,
                     CallRecord, Correction, Person, Seat, Signal, to_dict)
from .zoominfo.base import PAID_TOOL_COST_PER_RECORD, NotInPlan, ZoomInfoClient, ZoomInfoError

CONTACT_COST = PAID_TOOL_COST_PER_RECORD["enrich_contacts"]
EUROPE = rules.EUROPE
COMPANY_SIGNAL_COST = PAID_TOOL_COST_PER_RECORD["enrich_company_signals"]


# Scoop topics that name an event, used when the Scoop's type doesn't (see _detect).
TOPIC_AS_TYPE = {"Acquisitions": "Mergers & Acquisitions (M&A)",
                 "Facilities Relocation/Expansion": "Facilities Relocation / Expansion"}

def _short(text: str) -> str:
    """'Is hiring 40 roles' -> 'hiring 40 roles' for the account headline. Other text is left as written."""
    if text.lower().startswith("is "):
        t = text[3:]
        return t[0].lower() + t[1:] if t else t
    return text


def _role(title: str) -> str:
    """'Chief Financial Officer & Director, Finance, Aid Beauty' -> 'Chief Financial Officer' for the headline."""
    return (title or "").split(",")[0].split(" & ")[0].split(" and ")[0].strip() or title


def _relevant(text: str, keywords: List[str]) -> bool:
    t = (text or "").lower()
    return any(k in t for k in keywords)


class Run:
    def __init__(self, client: ZoomInfoClient, accounts: List[BookAccount], contacts: List[BookContact],
                 seller: Dict, seats_cfg: Dict, scoring_cfg: Dict, budget: int, top_k: int,
                 as_of: date, writer):
        self.run_id = uuid.uuid4().hex[:8]
        self.client, self.writer = client, writer
        self.seller, self.seats_cfg, self.cfg = seller, seats_cfg["seats"], scoring_cfg
        self.top_k, self.as_of = top_k, as_of
        self.since = (as_of - timedelta(days=seller.get("signal_window_days", 90))).isoformat()
        self.ledger = CreditLedger(budget, client.mode)
        self.book_contacts = contacts
        self.results: Dict[str, AccountResult] = {a.account_id: AccountResult(a) for a in accounts}
        self.plan: Dict = {}
        self.fallbacks: List[str] = []
        self.corrections: List[Correction] = []
        self.balance_start: Optional[float] = None  # ZoomInfo's own credit balance, from the first response
        self.crm_diff: List[Dict] = []
        self.feedback: List[Dict] = []
        self.writer_notes: List[str] = []
        self.timeline: List[str] = []
        self._people: Dict[str, Person] = {}
        self._crm_people: List[Person] = []
        self._new_leaders: Dict[str, set] = {}
        self._dropped_scoops = 0   # off-topic or over the per-account cap
        self._dropped_leaders = 0
        self._drafts: Dict[str, Dict] = {}  # account_id -> person_id -> Draft
        self._closed: set = set()  # action ids already sent in step 7
        self._sent_corrections: set = set()
        self.assistant = None  # set by the server: the conversational assistant over this run

    # Helpers -------------------------------------------------------------------
    def _free(self, step: str, tool: str, request: str, fn: Callable):
        """Run a free tool call. Returns None when it isn't in plan or fails; the receipt says why."""
        try:
            with self.ledger.call(step, tool, request) as rec:
                try:
                    out = fn()
                except NotInPlan as e:
                    rec.status, rec.note = "not_in_plan", str(e)
                    return None
                except ZoomInfoError as e:
                    rec.status, rec.note = "error", str(e)
                    return None
                rec.result_count = len(out) if isinstance(out, list) else 1
                if self.balance_start is None:
                    self.balance_start = getattr(self.client, "credits_remaining", None)
                return out
        except BudgetExceeded:  # free calls never hit this; kept for safety
            return None

    def _corr(self, record_type, zid, code, field, value, evidence) -> Correction:
        c = Correction(f"corr-{len(self.corrections) + 1}", record_type, zid, code, field, value,
                       evidence, self.as_of.isoformat())
        self.corrections.append(c)
        return c

    def _top(self) -> List[AccountResult]:
        return sorted((r for r in self.results.values() if r.rank), key=lambda r: r.rank)

    # Step 1 --------------------------------------------------------------------
    def step_plan(self) -> None:
        n = len(self.results)
        n_contacts = len(self.book_contacts)
        k = min(self.top_k, n)
        paid_upper = k * COMPANY_SIGNAL_COST + k * len(self.seats_cfg) * CONTACT_COST
        self.plan = {
            "context": f"Seller: {self.seller['product']}. Intent topics: {', '.join(self.seller['intent_topics'])}.",
            "context_source": "config/seller.json (stands in for ZoomInfo GTM Context)",
            "steps": [
                {"step": "2 Resolve", "tools": "search_companies, search_contacts", "calls": n + n_contacts, "credits": 0},
                {"step": "3 Detect", "tools": "search_intent, search_scoops, search_contacts", "calls": 2 + n, "credits": 0},
                {"step": "4 Committee", "tools": "search_contacts, find_recommended_contacts", "calls": k * (len(self.seats_cfg) + 1), "credits": 0},
                {"step": "5 Enrich", "tools": "enrich_company_signals, enrich_contacts", "calls": 2 * k,
                 "credits": paid_upper, "note": "upper bound; records already under management cost 0"},
            ],
            "paid_estimate_upper_bound": paid_upper,
            "budget": self.ledger.budget,
            "fits_budget": paid_upper <= self.ledger.budget,
            "if_over_budget": "Lower-priority seats become Budget-Held, each with an approve button.",
        }
        self.timeline.append(f"Plan: up to {paid_upper} credits estimated against a budget of {self.ledger.budget}.")

    # Step 2 --------------------------------------------------------------------
    def step_resolve(self) -> None:
        for r in self.results.values():
            a = r.account
            rows = self._free("2 Resolve", "search_companies", f"name='{a.name}' domain='{a.domain or '-'}'",
                              lambda: self.client.search_companies(a.name, a.domain))
            if rows is None:
                r.resolution, r.company, r.candidates = ACCOUNT_LOOKUP_FAILED, None, []
                r.lookup_error = self.ledger.calls[-1].note if self.ledger.calls else "ZoomInfo call failed"
                continue
            r.resolution, r.company, r.candidates = scoring.resolve(a.name, a.domain, rows or [])
            r.scope_note = scoring.scope_note(a.name, r.company)

        for bc in self.book_contacts:
            r = self.results.get(bc.account_id)
            if not r or r.resolution != ACCOUNT_RESOLVED:
                continue
            full = f"{bc.first_name} {bc.last_name}"
            rows = self._free("2 Resolve", "search_contacts", f"CRM contact at {r.account.name} (name search)",
                              lambda: self.client.search_contacts(full_name=full)) or []
            here = [x for x in rows if x["company_id"] == r.company.company_id]
            elsewhere = [x for x in rows if x["company_id"] != r.company.company_id]
            if here:
                p = self._person(here[0], r, from_crm=True)
                p.state_reason = "CRM contact, still at the company in search"
                self._crm_seat_hint(p, bc)
            elif len(elsewhere) == 1:
                self._contact_left(r, bc, elsewhere[0])
            else:
                p = Person(f"crm-{bc.account_id}-{bc.last_name.lower()}", r.account.account_id,
                           bc.first_name, bc.last_name, bc.title, from_crm=True,
                           state=AMBIGUOUS if elsewhere else UNVERIFIED,
                           state_reason="Several people with this name" if elsewhere else "Not found in ZoomInfo search")
                self._crm_seat_hint(p, bc)

    def _person(self, row: Dict, r: AccountResult, from_crm: bool = False) -> Person:
        p = self._people.get(row["id"])
        if p:
            p.from_crm = p.from_crm or from_crm
            return p
        p = Person(row["id"], r.account.account_id, row["first_name"], row["last_name"], row.get("title", ""),
                   row.get("department", ""), row.get("level", ""), row.get("company_id", ""),
                   row.get("company_name", ""), row.get("start_date", ""), row.get("country", ""),
                   from_crm=from_crm, has_email=row.get("has_email"))
        self._people[p.person_id] = p
        return p

    def _crm_seat_hint(self, p: Person, bc: BookContact) -> None:
        p.crm_role = bc.crm_role
        self._crm_people.append(p)

    def _contact_left(self, r: AccountResult, bc: BookContact, row: Dict) -> None:
        full = person_name(bc.first_name, bc.last_name)
        role = (bc.crm_role or "contact").replace("_", " ")
        old = Person(f"crm-{bc.account_id}-{bc.last_name.lower()}", r.account.account_id, bc.first_name,
                     bc.last_name, bc.title, from_crm=True, state=STALE,
                     state_reason=f"Left the company; ZoomInfo search shows {row['title']} at {row['company_name']}")
        self._crm_seat_hint(old, bc)
        # If the new employer is in the rep's book, the person belongs on that account: new pipeline there.
        new_home = next((x for x in self.results.values() if x.company
                         and x.company.company_id == row["company_id"]), None)
        home = new_home or r
        moved = self._person(row, home)
        moved.state, moved.previous_company = UNVERIFIED, r.account.name
        moved.state_reason = f"Former {role} at {r.account.name}; new company, not yet verified"
        moved.credits_to_verify = CONTACT_COST
        home.extra_people.append(moved)
        is_champion = bc.crm_role == "champion"
        pts = self.cfg["champion_left_points"] * (1.0 if is_champion else 0.5)
        sig = Signal(f"{r.account.account_id}-left-{row['id']}", r.account.account_id, "champion_left",
                     f"{full} ({role}) left; now {row['title']} at {row['company_name']}",
                     row.get("start_date", ""), source_tool="search_contacts",
                     short=f"{role} {full} left for {row['company_name']}")
        r.signals.append(scoring.weigh_signal(sig, pts, self.as_of, self.cfg))
        if not sig.state == SIGNAL_VERIFIED:  # start date unknown or old: still a real change, count it
            sig.state, sig.weight = SIGNAL_VERIFIED, pts
        if new_home:
            pts_in = self.cfg.get("champion_joined_points", 25) * (1.0 if is_champion else 0.5)
            joined = Signal(f"{new_home.account.account_id}-joined-{row['id']}", new_home.account.account_id,
                            "champion_joined",
                            f"{full}, your former {role} at {r.account.name}, joined as {row['title']}",
                            row.get("start_date", ""), source_tool="search_contacts",
                            short=f"your {r.account.name} {role} {bc.first_name} joined as {row['title']}")
            new_home.signals.append(scoring.weigh_signal(joined, pts_in, self.as_of, self.cfg))
            if joined.state != SIGNAL_VERIFIED:
                joined.state, joined.weight = SIGNAL_VERIFIED, pts_in
        self._corr("contact", row["id"], "CONFIRMED_JOB_CHANGE", "employer", row["company_name"],
                   f"CRM lists this person at {r.account.name}; ZoomInfo search agrees they moved. "
                   "An agent-side confirmation raises confidence in the record.")
        self.crm_diff.append({"op": "update_contact", "account": r.account.name, "contact": full,
                              "field": "status", "from": "active", "to": f"left; now at {row['company_name']}"})
        self.timeline.append(f"{r.account.name}: {full} ({role}) has left for {row['company_name']}.")

    # Step 3 --------------------------------------------------------------------
    def step_detect(self) -> None:
        resolved = [r for r in self.results.values() if r.resolution == ACCOUNT_RESOLVED]
        self._detect(resolved)
        ranked = sorted((r for r in resolved if r.why_now_strength == "strong"),
                        key=lambda r: r.why_now_score, reverse=True)
        for i, r in enumerate(ranked[: self.top_k], start=1):
            r.rank = i
        self.timeline.append("Ranked: " + ", ".join(f"{r.account.name} ({r.why_now_score})" for r in self._top()))

    def _detect(self, accounts: List[AccountResult]) -> None:
        resolved = {r.company.company_id: r for r in accounts}
        ids = list(resolved)
        topics = self.seller["intent_topics"]
        intent = self._free("3 Detect", "search_intent", f"{len(ids)} companies x {len(topics)} topics",
                            lambda: self.client.search_intent(ids, topics))
        scoop_topics = [str(t) for t in self.seller.get("scoop_topic_ids", [])]
        scoops = self._free("3 Detect", "search_scoops",
                            f"{len(ids)} companies since {self.since}" + (f", topics {', '.join(scoop_topics)}" if scoop_topics else ""),
                            lambda: self.client.search_scoops(ids, self.since, scoop_topics))
        if intent is None and not any("Search Intent" in f for f in self.fallbacks):
            self.fallbacks.append("Search Intent unavailable: Scoops and new leaders carry 'why now'.")
        if intent is None and scoops is None and not any("Scoops unavailable" in f for f in self.fallbacks):
            self.fallbacks.append("Search Scoops unavailable too: leadership search is the only change signal.")

        for i in intent or []:
            r = resolved.get(i["company_id"])
            if not r:
                continue
            s = Signal(f"{r.account.account_id}-intent-{i['topic'].lower().replace(' ', '-')}", r.account.account_id,
                       "intent", f"Intent surge on {i['topic']} (score {i['score']})", i.get("date", ""),
                       source_tool="search_intent", short=f"researching {i['topic'].lower()}")
            r.signals.append(scoring.weigh_signal(s, scoring.intent_points(i["score"], self.cfg), self.as_of, self.cfg))
        keywords = [k.lower() for k in self.seller.get("relevance_keywords", [])]
        points = self.cfg["scoop_points"]
        kept: Dict[str, List[Signal]] = {}
        for sc in scoops or []:
            r = resolved.get(sc["company_id"])
            if not r:
                continue
            kind, desc = sc.get("type", ""), sc["description"]
            # ZoomInfo types a Scoop "Person-Based" when a person is quoted, even for an acquisition; the topic
            # says what happened, so a known event topic stands in for the type.
            for topic in sc.get("topics", []):
                if not points.get(kind) and topic in TOPIC_AS_TYPE:
                    kind = TOPIC_AS_TYPE[topic]
            pts = points.get(kind)
            if not pts:  # unlisted type or an open job posting: count it only if it's about our space
                if not (sc.get("topic_matched") or (keywords and _relevant(desc, keywords))):
                    self._dropped_scoops += 1
                    continue
                pts = points["default"]
            s = Signal(f"{r.account.account_id}-scoop-{sc['id']}", r.account.account_id, "scoop",
                       f"Scoop ({kind or 'event'}): {desc}", sc.get("date", ""),
                       source_tool="search_scoops", short=_short(desc))
            kept.setdefault(r.account.account_id, []).append(scoring.weigh_signal(s, pts, self.as_of, self.cfg))
        cap = self.cfg.get("max_scoops_counted", 99)
        for aid, sigs in kept.items():
            sigs.sort(key=lambda x: (-x.weight, x.date), reverse=False)
            self.results[aid].signals.extend(sigs[:cap])
            self._dropped_scoops += max(0, len(sigs) - cap)

        for cid, r in resolved.items():
            rows = self._free("3 Detect", "search_contacts", f"new leaders at {r.account.name} since {self.since}",
                              lambda: self.client.search_contacts(company_id=cid, levels=self.cfg["new_leader_levels"],
                                                                  departments=self.cfg["new_leader_departments"],
                                                                  started_after=self.since)) or []
            self._new_leaders[cid] = {x["id"] for x in rows}
            seat_words = [k for seat in self.seats_cfg for k in seat.get("keywords", [])]
            words = [k.lower() for k in self.seller.get("relevance_keywords", [])] + seat_words
            relevant = [x for x in rows if _relevant(x.get("title", ""), words)]
            self._dropped_leaders += len(rows) - min(len(relevant), self.cfg.get("max_new_leaders_counted", 99))
            for x in relevant[:self.cfg.get("max_new_leaders_counted", 99)]:
                # Live search filters on start date but doesn't return it, so the date is a lower bound there.
                exact = x.get("start_date", "")
                when = f"started {exact}" if exact else f"started after {x.get('started_after', self.since)}"
                s = Signal(f"{r.account.account_id}-leader-{x['id']}", r.account.account_id, "new_leader",
                           f"New {x['title']}: {person_name(x['first_name'], x['last_name'])} ({when})",
                           exact or x.get("started_after", self.since), source_tool="search_contacts",
                           short=f"new {_role(x['title'])}")
                r.signals.append(scoring.weigh_signal(s, self.cfg["new_leader_points"], self.as_of, self.cfg))

        if self._dropped_scoops or self._dropped_leaders:
            self.timeline.append(f"Detect: set aside {self._dropped_scoops} scoops and {self._dropped_leaders} new leaders "
                                 f"as off-topic for {self.seller['company']} or over the per-account cap.")
        for r in accounts:
            r.why_now_score, r.why_now_strength = scoring.why_now(r.signals, self.cfg)

    # Step 4 --------------------------------------------------------------------
    def step_committee(self, accounts: Optional[List[AccountResult]] = None) -> None:
        crm_people = self._crm_people
        for r in (accounts if accounts is not None else self._top()):
            cid = r.company.company_id
            rec_rows = self._free("4 Committee", "find_recommended_contacts", f"{r.account.name}",
                                  lambda: self.client.find_recommended_contacts(cid))
            if rec_rows is None and "Find Recommended Contacts unavailable" not in " ".join(self.fallbacks):
                self.fallbacks.append("Find Recommended Contacts unavailable: seats filled from Search Contacts alone.")
            rec_ids = {x["id"] for x in rec_rows or []}
            used = set()
            mine = [p for p in crm_people if p.account_id == r.account.account_id]
            for seat_cfg in self.seats_cfg:
                seat = Seat(seat_cfg["key"], seat_cfg["label"])
                crm = next((p for p in mine if p.crm_role == seat.seat_key
                            and p.state != STALE and p.person_id not in used), None)
                if crm:
                    seat.person, seat.fit_score, seat.fit_reason, seat.covered_by_crm = crm, 1.0, "CRM contact", True
                else:
                    rows = self._free("4 Committee", "search_contacts",
                                      f"{seat.label} at {r.account.name}: {'/'.join(seat_cfg['departments'])}, {'/'.join(seat_cfg['levels'])}",
                                      lambda: self.client.search_contacts(company_id=cid, departments=seat_cfg["departments"],
                                                                          levels=seat_cfg["levels"])) or []
                    if rec_rows:
                        rows += [x for x in rec_rows if x["department"] in seat_cfg["departments"]
                                 and x["level"] in seat_cfg["levels"] and x["id"] not in {y["id"] for y in rows}]
                    best = None
                    for x in rows:
                        if x["id"] in used:
                            continue
                        fit, why = scoring.seat_fit(x, seat_cfg, rec_ids, self._new_leaders.get(cid, set()))
                        if fit >= 0.5 and (best is None or fit > best[0]):
                            best = (fit, why, x)
                    if best:
                        p = self._person(best[2], r)
                        seat.person, seat.fit_score, seat.fit_reason = p, best[0], best[1]
                        seat.covered_by_crm = p.from_crm and p.state != STALE
                        replaced = next((q for q in mine if q.crm_role == seat.seat_key
                                         and q.state == STALE), None)
                        if replaced:
                            seat.fit_reason += f"; replaces {replaced.display_name}, who left"
                            self.crm_diff.append({"op": "add_contact", "account": r.account.name,
                                                  "contact": p.display_name, "seat": seat.label,
                                                  "note": "suggested; pending verification and rep approval"})
                if seat.person:
                    used.add(seat.person.person_id)
                r.seats.append(seat)
            covered = sum(1 for s in r.seats if s.covered_by_crm)
            r.single_threaded = covered == 1

    # Step 5 --------------------------------------------------------------------
    def step_enrich(self) -> None:
        """People chosen for outreach first (account rank, then seat priority), then account
        signals with whatever budget is left. Verifying who to contact matters more than extra evidence."""
        top = self._top()
        for r in top:
            queue = []
            for s in r.seats:
                p = s.person
                if not p or p.state != UNVERIFIED:
                    continue
                if p.has_email is False:  # search already said there's no email; a credit would buy nothing to send to
                    p.state_reason = "ZoomInfo search shows no email on file, so no credit was spent. Ask for an intro."
                    continue
                queue.append(p)
            self._enrich_people(r, queue, step="5 Enrich")
        for r in top:  # people outside the account (e.g. a champion at a new company) always need approval
            for p in r.extra_people:
                if p.state == UNVERIFIED:
                    p.credits_to_verify = CONTACT_COST
        self._enrich_company_signals(top)

    def _enrich_company_signals(self, top: List[AccountResult]) -> None:
        ids = [r.company.company_id for r in top]
        affordable = ids[: max(0, self.ledger.remaining // COMPANY_SIGNAL_COST)] if COMPANY_SIGNAL_COST else ids
        if not affordable:
            if ids:
                self.ledger.calls.append(CallRecord("5 Enrich", "enrich_company_signals", self.ledger.mode,
                                                    f"{len(ids)} top companies", "skipped_budget",
                                                    credits_estimated=len(ids) * COMPANY_SIGNAL_COST,
                                                    note="budget used on people first; account signals skipped"))
            return
        try:
            with self.ledger.call("5 Enrich", "enrich_company_signals", f"{len(affordable)} top companies",
                                  estimate=len(affordable) * COMPANY_SIGNAL_COST) as rec:
                try:
                    res = self.client.enrich_company_signals(affordable)
                except NotInPlan as e:
                    rec.status, rec.note = "not_in_plan", str(e)
                    return
                except ZoomInfoError as e:
                    rec.status, rec.note = "error", str(e)
                    return
                rec.credits_charged, rec.result_count = res.credits_charged, len(res.results)
                rec.note = "; ".join(res.notes)
                by_cid = {x["company_id"]: x["signals"] for x in res.results}
                for r in top:
                    for s in by_cid.get(r.company.company_id, []):
                        sig = Signal(f"{r.account.account_id}-cs-{s.get('id', len(r.signals))}", r.account.account_id,
                                     "company_signal", f"{s.get('type', 'signal').title()}: {s['description']}",
                                     s.get("date", ""), source_tool="enrich_company_signals",
                                     short=s["description"][0].lower() + s["description"][1:])
                        r.signals.append(scoring.weigh_signal(sig, self.cfg["company_signal_points"], self.as_of, self.cfg))
                    r.why_now_score, r.why_now_strength = scoring.why_now(r.signals, self.cfg)
        except BudgetExceeded:
            pass

    def _enrich_people(self, r: AccountResult, queue: List[Person], step: str) -> None:
        if not queue:
            return
        n_fit = self.ledger.remaining // CONTACT_COST if CONTACT_COST else len(queue)
        batch, held = queue[: min(n_fit, 10)], queue[min(n_fit, 10):]
        for p in held:
            p.state, p.credits_to_verify = BUDGET_HELD, CONTACT_COST
            p.state_reason = (f"Budget ran out before this person: {self.ledger.remaining} credits left "
                              f"for {len(queue)} people at {r.account.name}")
        if not batch:
            self.ledger.calls.append(CallRecord(step, "enrich_contacts", self.ledger.mode,
                                                f"{len(held)} people at {r.account.name}", "skipped_budget",
                                                credits_estimated=len(held) * CONTACT_COST,
                                                note="budget reached; people held for approval"))
            return
        try:
            with self.ledger.call(step, "enrich_contacts", f"{len(batch)} people at {r.account.name}",
                                  estimate=len(batch) * CONTACT_COST) as rec:
                try:
                    res = self.client.enrich_contacts([p.person_id for p in batch])
                except NotInPlan as e:
                    rec.status, rec.note = "not_in_plan", str(e)
                    return
                except ZoomInfoError as e:
                    rec.status, rec.note = "error", str(e)
                    return
                rec.credits_charged, rec.result_count = res.credits_charged, len(res.results)
                rec.note = "; ".join(res.notes)
                by_id = {x["id"]: x for x in res.results}
                for p in batch:
                    expected_cid = p.company_id or (r.company.company_id if r.company else "")
                    expected_domain = r.company.domain if (r.company and expected_cid == r.company.company_id) else ""
                    known = [d for d in r.account.email_domains.split(";") if d.strip()] if expected_domain else []
                    code = rules.apply_enrichment(p, by_id.get(p.person_id, {"match_status": "NO_MATCH"}),
                                                  expected_cid, expected_domain, known)
                    if code:
                        self._corr("contact", p.person_id, code, "email" if "EMAIL" in code else "employer",
                                   p.email_masked or "-", p.state_reason)
                        self.timeline.append(f"{r.account.name}: {p.display_name} held back ({p.state_reason}).")
        except BudgetExceeded:
            for p in batch:
                p.state, p.credits_to_verify = BUDGET_HELD, CONTACT_COST

    # Step 6 --------------------------------------------------------------------
    def step_decide(self) -> None:
        for r in self._top():
            self._write(r)
            self._build_actions(r)
        for r in self.results.values():
            if r.resolution == ACCOUNT_AMBIGUOUS:
                r.actions = [Action(f"{r.account.account_id}-pick", r.account.account_id, "pick_company",
                                    f"Pick the right company for {r.account.name}",
                                    " or ".join(f"{c.name} ({c.domain}, match {c.score})" for c in r.candidates),
                                    blocked_reason="Ambiguous match: nothing enriched until the rep picks")]

    def _write(self, r: AccountResult, only: Optional[List[Person]] = None) -> None:
        evidence = [s for s in r.signals if s.state == SIGNAL_VERIFIED]
        people = only if only is not None else [s.person for s in r.seats if s.person and rules.can_draft(s.person) is None]
        people += [p for p in r.extra_people if rules.can_draft(p) is None and (only is None)]
        seat_of = {s.person.person_id: s.label for s in r.seats if s.person}
        out = self.writer.write(self.seller, r, evidence, people, seat_of, include_why_now=(only is None))
        if only is None:
            r.why_now_text, r.why_now_writer = out["why_now"], out["writer"]
        bucket = self._drafts.setdefault(r.account.account_id, {})
        for d in out["drafts"]:
            bucket[d.person_id] = d
        self.writer_notes += [f"{r.account.name}: {n}" for n in out.get("notes", [])]

    def _build_actions(self, r: AccountResult) -> None:
        old = {a.action_id: a.decision for a in r.actions}
        drafts = self._drafts.get(r.account.account_id, {})
        acts: List[Action] = []
        aid = r.account.account_id
        for seat in r.seats:
            p = seat.person
            if not p:
                acts.append(Action(f"{aid}-{seat.seat_key}-find", aid, "find_person", f"No {seat.label} found",
                                   "Search returned no one who fits this seat. Ask the champion who owns it.",
                                   seat_key=seat.seat_key, blocked_reason="Empty seat"))
                continue
            block = rules.can_draft(p)
            if block is None:
                d = drafts.get(p.person_id)
                acts.append(Action(f"{aid}-{p.person_id}-out", aid, "outreach", f"Reach out to {p.display_name}",
                                   f"{seat.label} · {p.title}", person_id=p.person_id, seat_key=seat.seat_key, draft=d,
                                   blocked_reason="" if d else "Writer returned no draft with valid citations"))
            elif p.state == BUDGET_HELD:
                acts.append(Action(f"{aid}-{p.person_id}-approve", aid, "approve_credits",
                                   f"Approve {p.credits_to_verify} credit to verify {p.display_name}",
                                   f"{seat.label} · {p.title}. {p.state_reason}", person_id=p.person_id,
                                   seat_key=seat.seat_key, credits_needed=p.credits_to_verify,
                                   blocked_reason="Budget-Held"))
            else:
                acts.append(Action(f"{aid}-{p.person_id}-hold", aid, "hold", f"Hold: {p.display_name}",
                                   f"{seat.label} · {p.title}", person_id=p.person_id, seat_key=seat.seat_key,
                                   blocked_reason=block))
        for p in self._crm_people:  # CRM contacts who left: the draft to them is blocked, with the reason
            if p.account_id == aid and p.state == STALE:
                acts.append(Action(f"{aid}-{p.person_id}-blocked", aid, "hold",
                                   f"Don't email {p.display_name} at {r.account.name}",
                                   f"CRM still lists them as {p.crm_role.replace('_', ' ') or 'a contact'}.",
                                   person_id=p.person_id, seat_key=p.crm_role,
                                   blocked_reason=f"{p.state}: {p.state_reason}"))
        for p in r.extra_people:
            if p.previous_company:
                title, why = (f"Re-engage {p.display_name}",
                              f"{p.title}. Worked with you at {p.previous_company}; joined {p.company_name or r.account.name}.")
            else:
                title, why = f"Reach out to {p.display_name}", f"{p.title} · {p.country or 'location unknown'} · found by the assistant"
            if rules.can_draft(p) is None:
                d = drafts.get(p.person_id)
                blocked = "" if d else "Writer returned no draft with valid citations"
                acts.append(Action(f"{aid}-{p.person_id}-reengage", aid, "outreach", title, why,
                                   person_id=p.person_id, draft=d, blocked_reason=blocked))
            elif p.state in (UNVERIFIED, BUDGET_HELD) and p.credits_to_verify:
                acts.append(Action(f"{aid}-{p.person_id}-reengage", aid, "approve_credits",
                                   f"Approve {p.credits_to_verify} credit to verify {p.display_name}",
                                   f"{why} Not verified yet, so there's no draft.",
                                   person_id=p.person_id, credits_needed=p.credits_to_verify,
                                   blocked_reason="New person outside the review: approval required"))
            else:
                reason = rules.can_draft(p) or ""
                hold = f"Ask for an intro to {p.display_name}" if reason == rules.CONSENT_UNKNOWN else f"Hold: {p.display_name}"
                acts.append(Action(f"{aid}-{p.person_id}-hold", aid, "hold", hold,
                                   why, person_id=p.person_id, blocked_reason=reason))
        for a in acts:
            a.decision = old.get(a.action_id, "")
        r.actions = acts

    # Rep actions ---------------------------------------------------------------
    def find_person(self, person_id: str):
        for r in self.results.values():
            for s in r.seats:
                if s.person and s.person.person_id == person_id:
                    return r, s.person
            for p in r.extra_people:
                if p.person_id == person_id:
                    return r, p
        return None, None

    def approve_credits(self, person_id: str) -> Dict:
        r, p = self.find_person(person_id)
        if not p or p.state not in (BUDGET_HELD, UNVERIFIED) or not p.credits_to_verify:
            return {"ok": False, "error": "Nothing to approve for this person"}
        extra = p.credits_to_verify
        self.ledger.raise_budget(extra)
        self.timeline.append(f"Rep approved {extra} credit to verify {p.display_name} (budget now {self.ledger.budget}).")
        p.state = UNVERIFIED
        self._enrich_people(r, [p], step="5 Enrich (approved)")
        self.check_balance("5 Enrich (approved)")
        if rules.can_draft(p) is None:
            self._write(r, only=[p])
        self._build_actions(r)
        return {"ok": True, "state": p.state, "reason": p.state_reason}

    def decide(self, action_id: str, decision: str) -> Dict:
        if decision not in ("approved", "rejected", ""):
            return {"ok": False, "error": "decision must be approved or rejected"}
        for r in self.results.values():
            for a in r.actions:
                if a.action_id == action_id:
                    if a.kind != "outreach" or a.blocked_reason:
                        return {"ok": False, "error": "Only outreach actions with a draft can be approved"}
                    a.decision = decision
                    return {"ok": True}
        return {"ok": False, "error": "Unknown action"}

    # Step 7 --------------------------------------------------------------------
    def close_loop(self) -> Dict:
        """Simulated sending. Outcomes become records for ZoomInfo and a CRM diff."""
        sent = []
        for r in self._top():
            for a in r.actions:
                if a.kind == "outreach" and a.decision == "approved" and a.action_id not in self._closed:
                    self._closed.add(a.action_id)
                    outcome = (self.client.simulated_outcome(a.person_id)
                               if hasattr(self.client, "simulated_outcome") else "DELIVERED")
                    _, p = self.find_person(a.person_id)
                    sent.append({"account": r.account.name, "person": p.display_name, "outcome": outcome})
                    if outcome == "BOUNCED":
                        self._corr("contact", p.person_id, "BOUNCED", "email", p.email_masked,
                                   "Simulated send bounced; the enriched email is likely out of date.")
                    elif outcome == "WRONG_PERSON":
                        self._corr("contact", p.person_id, "WRONG_PERSON", "title", p.title,
                                   "Simulated reply: this person says they no longer hold this role.")
                    else:
                        self._corr("contact", p.person_id, "CONFIRMED", "email", p.email_masked,
                                   f"Simulated send {outcome.lower()}; record confirmed by an agent outcome.")
                    if a.seat_key:
                        self.crm_diff.append({"op": "set_role", "account": r.account.name, "contact": p.display_name,
                                              "seat": a.seat_key, "note": f"outreach {outcome.lower()}"})
        for c in self.corrections:
            if c.outcome_code.startswith("CONFIRMED") or c.correction_id in self._sent_corrections:
                continue
            self._sent_corrections.add(c.correction_id)
            message = (f"[{c.outcome_code}] {c.record_type} {c.zoominfo_id}, field '{c.field}': {c.evidence} "
                       f"(observed {c.observed_at} by an agent run {self.run_id})")
            try:
                status = self.client.submit_feedback("DATA_QUALITY", message)["status"]
            except NotInPlan as e:
                status = f"not sent: {e}"
            self.feedback.append({"category": "DATA_QUALITY", "message": message, "status": status})
        return {"sent": sent}

    def pick_company(self, account_id: str, company_id: str) -> Dict:
        """The rep resolves an ambiguous account. The engine then runs steps 3 to 6 for it alone."""
        r = self.results.get(account_id)
        if not r or r.resolution != ACCOUNT_AMBIGUOUS:
            return {"ok": False, "error": "This account isn't waiting for a pick"}
        c = next((c for c in r.candidates if c.company_id == company_id), None)
        if not c:
            return {"ok": False, "error": "Unknown company for this account"}
        r.resolution, r.company, r.actions = ACCOUNT_RESOLVED, c, []
        self.timeline.append(f"Rep picked {c.name} ({c.country or c.domain}) for {r.account.name}.")
        self._detect([r])
        if r.why_now_strength == "strong":
            r.rank = max((x.rank for x in self.results.values() if x.rank), default=0) + 1
            self.step_committee([r])
            self._enrich_people(r, [s.person for s in r.seats if s.person and s.person.state == UNVERIFIED],
                                step="5 Enrich (after pick)")
            self.check_balance("5 Enrich (after pick)")
            self._write(r)
            self._build_actions(r)
        return {"ok": True, "strength": r.why_now_strength}

    # What the account list shows: a headline, what ZoomInfo gave, where it fell short --------
    # The headline leads with what happened at the company (a Scoop), then who changed. A champion's move
    # still comes first, because it changes who the AE calls.
    _HEADLINE_ORDER = {"champion_joined": 0, "champion_left": 1, "scoop": 2, "company_signal": 3,
                       "new_leader": 4, "intent": 5}

    def _annotate(self, r: AccountResult) -> None:
        name = r.account.name
        verified = [s for s in r.signals if s.state == SIGNAL_VERIFIED]
        if r.resolution == ACCOUNT_AMBIGUOUS:
            where = " and ".join(c.domain or c.city or c.country for c in r.candidates)
            r.headline = f"{len(r.candidates)} companies named {name} in ZoomInfo ({where}). Pick the right one."
        elif r.resolution == ACCOUNT_LOOKUP_FAILED:
            r.headline = f"ZoomInfo lookup failed ({getattr(r, 'lookup_error', 'error')}). Not the same as not found."
        elif r.resolution != ACCOUNT_RESOLVED:
            r.headline = "Not found in ZoomInfo."
        elif r.scope_note and not r.rank:
            r.headline = f"Not enough signal. Data comes back for {r.company.name} as a whole."
        elif not verified:
            r.headline = "No recent signal."
        else:
            # Ties go to the signal that names more of what the seller sells.
            words = [k.lower() for k in self.seller.get("relevance_keywords", [])]
            fit = lambda s: sum(1 for k in words if k in s.summary.lower())
            top = sorted(verified, key=lambda s: (self._HEADLINE_ORDER.get(s.kind, 9), -s.weight, -fit(s)))
            parts = [s.short or s.summary for s in top[:2]]
            line = "; ".join(parts) if len("; ".join(parts)) <= 110 else parts[0]
            if len(line) > 140:  # long Scoop text: cut at a word, the full text is under Why now
                line = line[:140].rsplit(" ", 1)[0].rstrip(",;:") + "…"
            if r.why_now_strength == "strong" and r.rank:
                r.headline = line[0].upper() + line[1:]
            elif r.why_now_strength == "strong":
                r.headline = f"Next in line after this week's top {self.top_k}: {line}"
            else:
                r.headline = f"Only a weak signal: {line}"

        people = [s.person for s in r.seats if s.person] + list(r.extra_people)
        used = []
        kinds = {s.kind for s in verified}
        for kind, label in (("intent", "intent"), ("scoop", "Scoops"), ("new_leader", "new leader"),
                            ("champion_left", "job change"), ("champion_joined", "job change"),
                            ("company_signal", "company signals")):
            if kind in kinds and label not in used:
                used.append(label)
        if any("ZoomInfo recommended" in s.fit_reason for s in r.seats):
            used.append("recommended contacts")
        n_ver = sum(1 for p in people if p.state == VERIFIED)
        if n_ver:
            used.append(f"{n_ver} {'person' if n_ver == 1 else 'people'} verified")
        if any(p.contactable is False for p in people):
            used.append("opt-out caught")
        r.zoominfo_used = used

        gaps = []
        if r.resolution == ACCOUNT_AMBIGUOUS:
            gaps.append({"text": "Search gives no match score or parent and child flag, so the records look alike", "item": "R7"})
        if r.scope_note:
            gaps.append({"text": f"No division-level record: data covers all of {r.company.name}", "item": "R7"})
        if kinds & {"champion_left", "champion_joined"}:
            gaps.append({"text": "No job-change alert: found by a name search each week", "item": "R4"})
        if any(p.state == STALE and "domain" in p.state_reason for p in people):
            gaps.append({"text": "A record looked current but the email is at a past employer: no per-field confidence", "item": "R6"})
        if any(p.state == VERIFIED and p.contactable is None and p.country in EUROPE for p in people):
            gaps.append({"text": "No consent basis returned for European contacts", "item": "R6"})
        n_committee = sum(1 for c in self.ledger.calls if c.step == "4 Committee" and name in c.request)
        if n_committee >= 3:
            gaps.append({"text": f"Building the buying committee took {n_committee} calls", "item": "R7"})
        paid = [c for c in self.ledger.calls if c.credits_estimated and name in c.request]
        if paid:
            gaps.append({"text": "No cost preview before enriching: the estimate is ours", "item": "R3"})
        if any(s.kind == "scoop" for s in r.signals) and self.seller.get("scoop_topic_ids"):
            gaps.append({"text": "Signals aren't filtered to the seller by default: Mirage passes its own topic IDs", "item": "R2"})
        ids = {p.person_id for p in people}
        if any(c.zoominfo_id in ids and not c.outcome_code.startswith("CONFIRMED") for c in self.corrections):
            gaps.append({"text": "Feedback can't point to a record ID or outcome code", "item": "R6"})
        r.gaps = gaps

    # Whole run -------------------------------------------------------------------
    def check_balance(self, step: str) -> None:
        """ZoomInfo's balance header shows the balance before a call's own charge, so after paid calls one more
        free call is needed to read the true balance. Live only; costs nothing."""
        if self.client.mode != "live" or not any(c.credits_estimated for c in self.ledger.calls):
            return
        r = next((r for r in self.results.values() if r.company), None)
        if r:
            self._free(step, "search_companies", f"balance check after paid calls ({r.account.name})",
                       lambda: self.client.search_companies(r.company.name, r.company.domain))

    def zoominfo_balance(self) -> Dict:
        now = getattr(self.client, "credits_remaining", None)
        start = self.balance_start
        return {"start": start, "now": now,
                "charged": None if start is None or now is None else int(round(start - now))}

    def execute(self) -> "Run":
        self.step_plan()
        self.step_resolve()
        self.step_detect()
        self.step_committee()
        self.step_enrich()
        self.check_balance("5 Enrich")
        self.step_decide()
        return self

    def metrics(self) -> Dict:
        acts = [a for r in self.results.values() for a in r.actions]
        outreach = [a for a in acts if a.kind == "outreach" and not a.blocked_reason]
        approved = [a for a in outreach if a.decision == "approved"]
        bad = []
        for a in outreach:
            _, p = self.find_person(a.person_id)
            if p is None or rules.can_draft(p) is not None:
                bad.append(a.action_id)
        charged = self.ledger.charged_total
        return {
            "accounts_in_book": len(self.results),
            "resolved": sum(1 for r in self.results.values() if r.resolution == ACCOUNT_RESOLVED),
            "ambiguous": sum(1 for r in self.results.values() if r.resolution == ACCOUNT_AMBIGUOUS),
            "ranked": len(self._top()),
            "outreach_ready": len(outreach),
            "approved": len(approved),
            "held_or_blocked": sum(1 for a in acts if a.blocked_reason),
            "drafts_on_non_verified_people": len(bad),  # guardrail: must be 0
            "over_budget": charged > self.ledger.budget,  # guardrail: must be False
            "credits_per_outreach_ready_action": round(charged / len(outreach), 2) if outreach else None,
            "credits_per_approved_action": round(charged / len(approved), 2) if approved else None,
        }

    def to_dict(self) -> Dict:
        for r in self.results.values():
            self._annotate(r)
        accounts = sorted(self.results.values(), key=lambda r: (r.rank or 99, -r.why_now_score))
        out_accounts = [to_dict(r) for r in accounts]
        return {
            "run_id": self.run_id, "mode": self.client.mode, "as_of": self.as_of.isoformat(),
            "seller": self.seller["company"], "plan": self.plan, "accounts": out_accounts,
            "receipt": {"summary": self.ledger.summary(), "calls": to_dict(self.ledger.calls),
                        "zoominfo_balance": self.zoominfo_balance()},
            "fallbacks": self.fallbacks, "corrections": to_dict(self.corrections),
            "crm_diff": self.crm_diff, "feedback": self.feedback, "writer_notes": self.writer_notes,
            "timeline": self.timeline, "metrics": self.metrics(),
            "chat": self.assistant.to_dict() if self.assistant else [],
            "sent_action_ids": sorted(self._closed),
            "examples": self.examples(accounts),
        }

    @staticmethod
    def examples(accounts: List[AccountResult]) -> List[str]:
        """Suggested questions for the assistant, built from this run's ranked accounts."""
        ranked = [r.account.name for r in accounts if r.rank]
        out = []
        if ranked:
            out.append(f"Who should I contact at {ranked[0]}?")
        if len(ranked) > 1:
            out.append(f"Why is {ranked[1]} on this week's list?")
        if len(ranked) > 2:
            out.append(f"Who runs supply chain at {ranked[2]}?")
        return out + ["How many credits have we used?"]
