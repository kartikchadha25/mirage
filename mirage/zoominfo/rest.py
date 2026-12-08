"""Live client for the ZoomInfo GTM API (OAuth 2.0 client credentials).

Checked against a live free-tier account on 2026-12-06:
- POST /data/v1/companies/search   returns name, website, country, city, state, employees, revenue. No match score,
                                   no parent. Filters: companyName, companyWebsite, country, parentId, ultimateParentId.
- POST /data/v1/contacts/search    free. Returns jobTitle, contactAccuracyScore (75-99), validDate, lastUpdatedDate,
                                   has* flags and do-not-call flags. It does NOT return department, management level,
                                   country or start date: those are request filters only, so we tag each row with the
                                   filter that found it and read the level from the title.
- POST /data/v1/scoops/search      free, filters by companyId, publishedStartDate and scoopTopic (topic IDs).
- POST /data/v1/intent/search      cannot filter by company. On the free plan the topic list is empty and the API
                                   answers 400 "Invalid 'topics'", which we report as not in plan.
- GET  /copilot/v1/contacts/recommendations   free, ranked, returns ids and a text brief (no names).
- POST /data/v1/contacts/enrich    paid (1 data credit per new record). Match status per record.
Every response carries x-usage-credit-remaining, which we read to report real spend.
"""
import re
from datetime import date, timedelta
import time
from typing import Dict, List, Optional, Sequence

import requests

from .base import EnrichResult, NotInPlan, PAID_TOOL_COST_PER_RECORD, ZoomInfoClient, ZoomInfoError

JSONAPI = "application/vnd.api+json"
USER_AGENT = "mirage-prototype/0.1"  # the gateway may 403 the default python-requests UA
MIN_GAP_S = 0.22                       # the API allows 5 requests per second

PATHS = {
    "companies_search": "/data/v1/companies/search",
    "contacts_search": "/data/v1/contacts/search",
    "contacts_enrich": "/data/v1/contacts/enrich",
    "intent_search": "/data/v1/intent/search",
    "scoops_search": "/data/v1/scoops/search",
    "scoops_enrich": "/data/v1/scoops/enrich",  # stands in for MCP's Enrich Company Signals; checked live 2026-12-06
    "recommendations": "/copilot/v1/contacts/recommendations",
}

# Our seat config -> ZoomInfo filters. "Supply Chain", "Security" and "Procurement" are job functions in
# ZoomInfo, not departments.
DEPARTMENT_FILTER = {
    "Supply Chain": ("jobFunction", "Supply Chain,Logistics"),
    "Operations": ("department", "Operations"),
    "Finance": ("department", "Finance"),
    "IT": ("department", "Information Technology"),
    "Engineering": ("department", "Engineering & Technical"),
    "Security": ("jobFunction", "Information Security"),
    "Procurement": ("jobFunction", "Sourcing / Procurement"),
}
LEVEL_FILTER = {"C-Level": "C Level Exec", "VP": "VP Level Exec", "Director": "Director", "Manager": "Manager"}

ENRICH_FIELDS = ["id", "firstName", "lastName", "email", "phone", "mobilePhone", "jobTitle", "managementLevel",
                 "companyId", "companyName", "companyWebsite", "country", "withinEu", "positionStartDate",
                 "lastUpdatedDate", "validDate", "contactAccuracyScore", "personHasMoved", "noticeProvidedDate",
                 "directPhoneDoNotCall", "mobilePhoneDoNotCall"]


def level_from_title(title: str) -> str:
    t = f" {title.lower()} "
    if re.search(r"\bchief\b|\bc[a-z]o\b|\bpresident\b", t) and "vice president" not in t:
        return "C-Level"
    if "vice president" in t or re.search(r"\bs?vp\b|\bevp\b|\bhead of\b", t):
        return "VP"
    if "director" in t:
        return "Director"
    if "manager" in t or "lead" in t:
        return "Manager"
    return ""


def _domain(url: Optional[str]) -> str:
    return (url or "").replace("https://", "").replace("http://", "").replace("www.", "").strip("/")


class RestClient(ZoomInfoClient):
    mode = "live"

    def __init__(self, client_id: str, client_secret: str, token_url: str, api_base: str,
                 timeout: float = 20.0):
        if not (client_id and client_secret):
            raise ZoomInfoError("ZOOMINFO_CLIENT_ID and ZOOMINFO_CLIENT_SECRET are required for live mode")
        self._id, self._secret = client_id, client_secret
        self.token_url, self.base = token_url, api_base.rstrip("/")
        self.timeout = timeout
        self._token: Optional[str] = None
        self._token_expiry = 0.0
        self._last_call = 0.0
        self.credits_remaining: Optional[float] = None  # from the x-usage-credit-remaining header
        self.flaky_retries = 0  # 400s on valid filter values that passed on retry
        self.bytes_received = 0  # raw response size, to compare with what a decision returns
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept": JSONAPI})

    # Auth and transport --------------------------------------------------------
    def _bearer(self) -> str:
        if self._token and time.time() < self._token_expiry - 60:
            return self._token
        resp = self.session.post(
            self.token_url,
            data={"grant_type": "client_credentials"},
            auth=(self._id, self._secret),
            # The token endpoint answers HTTP 500 if Accept is the JSON:API type the data endpoints need.
            headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
            timeout=self.timeout,
        )
        if resp.status_code != 200:
            raise ZoomInfoError(f"token request failed: HTTP {resp.status_code}")
        body = resp.json()
        self._token = body["access_token"]
        self._token_expiry = time.time() + float(body.get("expires_in", 900))
        return self._token

    def _send(self, tool: str, method: str, path: str, **kw) -> Dict:
        for attempt in range(3):
            wait = MIN_GAP_S - (time.time() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.time()
            try:
                resp = self.session.request(method, self.base + path, timeout=self.timeout,
                                            headers={"Authorization": f"Bearer {self._bearer()}",
                                                     "Content-Type": JSONAPI}, **kw)
            except (requests.ConnectionError, requests.Timeout) as e:
                # Seen live (7 Dec): ZoomInfo reset the connection on a company search. Free calls retry. A paid call
                # does not, because the request may have been charged before the connection dropped.
                if tool not in PAID_TOOL_COST_PER_RECORD and attempt < 2:
                    time.sleep(0.8 + attempt)
                    continue
                raise ZoomInfoError(f"{tool}: network error talking to ZoomInfo ({type(e).__name__})") from e
            if resp.status_code == 429 and attempt < 2:
                time.sleep(1.0 + attempt)
                continue
            # Seen live: issuing a new token for the same app revokes the previous one ("session has expired"),
            # so a second worker or agent on the same app logs this one out. Get a fresh token and retry once.
            if resp.status_code == 401 and attempt == 0:
                self._token, self._token_expiry = None, 0.0
                continue
            # Seen live: a valid jobFunction value is sometimes rejected with 400, then accepted on retry.
            if resp.status_code == 400 and "is invalid - it must be" in resp.text and attempt < 2:
                self.flaky_retries += 1
                time.sleep(0.6 + attempt)
                continue
            break
        self.bytes_received += len(getattr(resp, "content", b"") or b"")
        remaining = resp.headers.get("x-usage-credit-remaining")
        if remaining is not None:
            try:
                self.credits_remaining = float(remaining)
            except ValueError:
                pass
        if resp.status_code == 403:
            raise NotInPlan(tool, "HTTP 403 (scope or entitlement)")
        if resp.status_code == 404:
            raise NotInPlan(tool, "HTTP 404")
        if resp.status_code == 400 and "Invalid 'topics'" in resp.text:
            raise NotInPlan(tool, "no intent topics on this plan (the API reports it as invalid topics)")
        if resp.status_code >= 400:
            detail = ""
            try:
                detail = "; ".join(e.get("detail", "") for e in resp.json().get("errors", []))
            except ValueError:
                pass
            raise ZoomInfoError(f"{tool}: HTTP {resp.status_code} {detail}".strip())
        return resp.json()

    def _post(self, tool: str, path_key: str, data_type: str, attributes: Dict, params: Optional[Dict] = None) -> Dict:
        return self._send(tool, "POST", PATHS[path_key], params=params,
                          json={"data": {"type": data_type, "attributes": attributes}})

    @staticmethod
    def _rows(body: Dict) -> List[Dict]:
        rows = body.get("data") or []
        if isinstance(rows, dict):
            rows = [rows]
        return [{"id": str(r.get("id", "")), "_meta": r.get("meta") or {}, **(r.get("attributes") or {})} for r in rows]

    @staticmethod
    def _contact(r: Dict, department: str = "", level: str = "") -> Dict:
        company = r.get("company") or {}
        title = r.get("jobTitle", "") or ""
        return {
            "id": r["id"],
            "first_name": r.get("firstName", ""), "last_name": r.get("lastName", ""),
            "title": title,
            "department": department,
            "level": level_from_title(title) or level,
            "company_id": str(company.get("id", r.get("companyId", ""))),
            "company_name": company.get("name", r.get("companyName", "")),
            "start_date": "",
            "country": "",
            "accuracy": r.get("contactAccuracyScore"),
            "valid_date": (r.get("validDate") or "")[:10],
            "has_email": r.get("hasEmail"),
            "phone_dnc": bool(r.get("directPhoneDoNotCall") or r.get("mobilePhoneDoNotCall")),
        }

    # Free tools ----------------------------------------------------------------
    def search_companies(self, name: str, domain: str = "") -> List[Dict]:
        attrs = {"companyWebsite": domain} if domain else {"companyName": name}
        rows = self._rows(self._post("search_companies", "companies_search", "CompanySearch", attrs))
        if domain and not rows:  # fall back to the name when the domain finds nothing
            rows = self._rows(self._post("search_companies", "companies_search", "CompanySearch", {"companyName": name}))
        return [{"id": r["id"], "name": r.get("name", ""), "domain": _domain(r.get("website")),
                 "parent_name": "", "employees": r.get("employeeCount"),
                 "city": ", ".join(x for x in (r.get("city"), r.get("state")) if x),
                 "industry": "", "country": r.get("country", "")} for r in rows]

    def search_contacts(self, company_id=None, full_name="", departments=None, levels=None,
                        started_after="", countries=None) -> List[Dict]:
        base: Dict = {}
        if company_id:
            base["companyId"] = company_id
        if full_name:
            base["fullName"] = full_name
        if levels:
            base["managementLevel"] = ",".join(LEVEL_FILTER.get(l, l) for l in levels)
        if countries:
            base["country"] = ",".join(countries)
        if started_after:
            base["positionStartDateMin"] = started_after
        # One call per department, because results don't say which department a person is in.
        groups = [(d, DEPARTMENT_FILTER.get(d)) for d in (departments or [])] or [("", None)]
        out, seen = [], set()
        for dept, flt in groups:
            attrs = dict(base)
            if flt:
                attrs[flt[0]] = flt[1]
            for r in self._rows(self._post("search_contacts", "contacts_search", "ContactSearch", attrs)):
                if r["id"] in seen:
                    continue
                seen.add(r["id"])
                c = self._contact(r, department=dept, level=(levels[0] if levels and len(levels) == 1 else ""))
                if started_after:
                    c["started_after"] = started_after
                out.append(c)
        return out

    def search_intent(self, company_ids: List[str], topics: List[str]) -> List[Dict]:
        # The API has no company filter for intent: search by topic, then keep our accounts.
        rows = self._rows(self._post("search_intent", "intent_search", "IntentSearch", {"topics": topics}))
        return [{"company_id": str((r.get("company") or {}).get("id", r.get("companyId", ""))),
                 "topic": r.get("topic", ""), "score": r.get("signalScore", 0),
                 "date": (r.get("signalDate") or "")[:10]}
                for r in rows if str((r.get("company") or {}).get("id", r.get("companyId", ""))) in company_ids]

    def search_scoops(self, company_ids: List[str], since: str, topic_ids: Sequence[str] = ()) -> List[Dict]:
        """Scoops per company, filtered to the seller's Scoop topics when given.

        Live 2026-12-06: unfiltered, a large account has 100-300 Scoops in 90 days and a quarter are job postings,
        so the first page missed most relevant ones. With the topic filter (REST name `scoopTopic`, singular; the
        MCP calls it `scoopTopics`) 54 of 71 matched the seller's keywords, against 93 of 766 unfiltered.
        Companies with no topic-tagged Scoops (often private or mid-market) fall back to the unfiltered page.
        Topics are returned too: the Kenvue acquisition was typed "Person-Based" with topic "Acquisitions".
        """
        out = []
        for cid in company_ids:  # one company per call keeps the 25-row page from being used up by one account
            rows, filtered = [], True
            if topic_ids:
                rows = self._rows(self._post("search_scoops", "scoops_search", "ScoopSearch",
                                             {"companyId": cid, "publishedStartDate": since,
                                              "scoopTopic": ",".join(topic_ids)}, params={"page[size]": 25}))
            if not rows:
                filtered = False
                rows = self._rows(self._post("search_scoops", "scoops_search", "ScoopSearch",
                                             {"companyId": cid, "publishedStartDate": since}, params={"page[size]": 25}))
            for r in rows:
                types = r.get("types") or []
                first = types[0] if types else ""
                kind = (first.get("type") or first.get("name", "")) if isinstance(first, dict) else str(first)  # live: {"id", "type"}
                topics = [t.get("topic") or t.get("name", "") for t in (r.get("topics") or []) if isinstance(t, dict)]
                out.append({"id": r["id"], "company_id": str((r.get("company") or {}).get("id", cid)),
                            "type": kind, "description": r.get("description", ""), "department": "",
                            "date": (r.get("publishedDate") or "")[:10], "topics": topics,
                            "topic_matched": bool(topic_ids) and filtered})
        return out

    def find_recommended_contacts(self, company_id: str) -> List[Dict]:
        body = self._send("find_recommended_contacts", "GET", PATHS["recommendations"],
                          params={"filter[useCaseType]": "PROSPECTING", "filter[ziCompanyId]": company_id,
                                  "page[size]": 25})
        out = []
        for r in self._rows(body):
            brief = r.get("recommendedPersonBrief", "") or ""
            m = re.search(r"job_title:\s*([^|]+)", brief)
            title = m.group(1).strip() if m else ""
            # No names come back, so these only boost people that search also finds (department left blank
            # so the engine doesn't seat a nameless person).
            out.append({"id": r["id"], "first_name": "", "last_name": "", "title": title, "department": "",
                        "level": level_from_title(title), "company_id": str(company_id), "company_name": "",
                        "start_date": "", "country": "", "rank": r.get("rank"), "score": r.get("reRankingScore")})
        return out

    def submit_feedback(self, category: str, message: str) -> Dict:
        raise NotInPlan("submit_feedback", "MCP-only tool; payload shown in the receipt, not sent")

    # Paid tools ----------------------------------------------------------------
    def enrich_company_signals(self, company_ids: List[str]) -> EnrichResult:
        before = self.credits_remaining
        # Live 2026-12-06: Scoops enrich takes search-style filters (one companyId per call) and rejects
        # any outputFields list ("Invalid field requested"). It returned the same rows as free Scoops search.
        since = (date.today() - timedelta(days=90)).isoformat()
        rows: List[Dict] = []
        for c in company_ids:
            rows += [dict(r, companyId=r.get("companyId") or c) for r in self._rows(self._post(
                "enrich_company_signals", "scoops_enrich", "ScoopEnrich",
                {"companyId": str(c), "publishedStartDate": since}, params={"page[size]": 10}))]
        results: Dict[str, List[Dict]] = {}
        for r in rows:
            cid = str((r.get("company") or {}).get("id", r.get("companyId", "")))
            types = r.get("types") or []
            kind = ((types[0].get("type") or types[0].get("name")) if types and isinstance(types[0], dict) else (types[0] if types else "scoop"))
            results.setdefault(cid, []).append({"id": r["id"], "type": str(kind or "scoop"),
                                                "description": r.get("description", ""),
                                                "date": (r.get("publishedDate") or "")[:10]})
        return self._result([{"company_id": k, "signals": v} for k, v in results.items()], before,
                            PAID_TOOL_COST_PER_RECORD["enrich_company_signals"] * len(company_ids))

    def enrich_contacts(self, person_ids: List[str]) -> EnrichResult:
        before = self.credits_remaining
        body = self._post("enrich_contacts", "contacts_enrich", "ContactEnrich", {
            "matchPersonInput": [{"personId": p} for p in person_ids],
            "outputFields": ENRICH_FIELDS,
        })
        results, matched = [], 0
        for r in self._rows(body):
            status = r["_meta"].get("matchStatus") or r.get("matchStatus") or "FULL_MATCH"
            if status == "LIMIT_EXCEEDED":
                raise ZoomInfoError("enrich_contacts: LIMIT_EXCEEDED (out of credits)")
            matched += 1 if status == "FULL_MATCH" else 0
            employer = r.get("company") or {}  # live: the employer comes back nested as {id, name, website}
            moved = r.get("personHasMoved")  # live: a string such as "Uncertain", not a boolean
            results.append({
                "id": r["id"], "match_status": status, "email": r.get("email", "") or "",
                "phone": r.get("phone", "") or r.get("mobilePhone", "") or "",
                "company_id": str(employer.get("id") or r.get("companyId") or ""),
                "company_domain": _domain(employer.get("website") or r.get("companyWebsite")),
                "title": r.get("jobTitle", ""),
                "last_verified": (r.get("validDate") or r.get("lastUpdatedDate") or "")[:10],
                "accuracy": r.get("contactAccuracyScore"),
                "country": r.get("country", ""),
                "within_eu": r.get("withinEu"),
                "notice_provided": (r.get("noticeProvidedDate") or "")[:10],
                "person_has_moved": moved if isinstance(moved, bool) else (str(moved).lower() in ("yes", "true")
                                                                          if moved not in (None, "", "Uncertain") else None),
                "start_date": (r.get("positionStartDate") or "")[:10],
                # ZoomInfo returns no email opt-out or consent field, so contactability stays unknown.
                "opt_out": None,
            })
        return self._result(results, before, matched * PAID_TOOL_COST_PER_RECORD["enrich_contacts"])

    def _result(self, results: List[Dict], before: Optional[float], estimate: int) -> EnrichResult:
        after = self.credits_remaining
        if before is not None and after is not None:
            seen = int(round(before - after))
            # Live check 2026-12-06: the header on a response shows the balance before that call's own charge,
            # so the before/after difference runs one call behind. Count the larger number against the budget.
            return EnrichResult(results, max(seen, estimate), usage_reported=True,
                                notes=[f"Header difference {seen}, estimate {estimate}; counted {max(seen, estimate)} "
                                       "(the usage header lags one call)"])
        return EnrichResult(results, estimate, usage_reported=False,
                            notes=["No usage header seen before this call; charge shown is the estimate"])
