"""Data shapes shared by the engine, the clients, the server and the tests."""
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

# Verification states for people (brief, section 3).
UNVERIFIED = "Unverified candidate"
VERIFIED = "Verified"
BUDGET_HELD = "Budget-Held"
STALE = "Stale/Conflict"
AMBIGUOUS = "Ambiguous"

# Verification states for signals.
SIGNAL_VERIFIED = "Verified"
SIGNAL_INSUFFICIENT = "Insufficient Signal"

# Account resolution states.
ACCOUNT_RESOLVED = "Resolved"
ACCOUNT_AMBIGUOUS = "Ambiguous"
ACCOUNT_UNRESOLVED = "Not found"
ACCOUNT_LOOKUP_FAILED = "Lookup failed"  # the API call itself failed; never shown as "not found"


@dataclass
class BookAccount:
    """One row of the rep's book (the CRM stand-in)."""
    account_id: str
    name: str
    domain: str = ""
    owner: str = ""
    last_touch: str = ""
    email_domains: str = ""  # other email domains the CRM knows for this account, ";"-separated


@dataclass
class BookContact:
    """A contact the CRM already knows about."""
    account_id: str
    first_name: str
    last_name: str
    title: str = ""
    crm_role: str = ""  # seat key if the rep has tagged one


@dataclass
class CompanyMatch:
    company_id: str
    name: str
    domain: str
    score: float
    parent_name: str = ""
    country: str = ""
    city: str = ""  # HQ city and state, to tell same-name records apart
    employees: Optional[int] = None


@dataclass
class Signal:
    signal_id: str
    account_id: str
    kind: str  # intent | scoop | new_leader | champion_left | champion_joined | company_signal
    summary: str
    date: str  # ISO date, "" if unknown
    weight: float = 0.0
    state: str = SIGNAL_VERIFIED
    source_tool: str = ""
    short: str = ""  # a few words for the account headline


@dataclass
class Person:
    person_id: str  # ZoomInfo contact ID (or stand-in ID)
    account_id: str
    first_name: str
    last_name: str
    title: str
    department: str = ""
    level: str = ""
    company_id: str = ""
    company_name: str = ""
    start_date: str = ""
    country: str = ""
    previous_company: str = ""  # set when a known contact moved here from another account
    found_by: str = ""  # "" (the review) | "assistant"
    from_crm: bool = False
    crm_role: str = ""  # seat key the rep tagged in the CRM, if any
    state: str = UNVERIFIED
    state_reason: str = ""
    email_masked: str = ""
    phone_masked: str = ""
    contactable: Optional[bool] = None  # None = unknown
    last_verified: str = ""
    credits_to_verify: int = 0
    has_email: Optional[bool] = None  # from live search; None = not reported

    @property
    def display_name(self) -> str:
        from .privacy import person_name
        return person_name(self.first_name, self.last_name)


@dataclass
class Seat:
    seat_key: str
    label: str
    person: Optional[Person] = None
    fit_score: float = 0.0
    fit_reason: str = ""
    covered_by_crm: bool = False  # filled by someone the rep already works with


@dataclass
class Draft:
    person_id: str
    subject: str
    body: str
    cited_evidence_ids: List[str]
    writer: str  # "claude" | "template"


@dataclass
class Action:
    action_id: str
    account_id: str
    kind: str  # outreach | approve_credits | reengage | fill_seat | pick_company | find_person
    title: str
    detail: str
    person_id: str = ""
    seat_key: str = ""
    credits_needed: int = 0
    draft: Optional[Draft] = None
    decision: str = ""  # "" | approved | rejected
    blocked_reason: str = ""


@dataclass
class AccountResult:
    account: BookAccount
    resolution: str = ACCOUNT_UNRESOLVED
    lookup_error: str = ""
    company: Optional[CompanyMatch] = None
    candidates: List[CompanyMatch] = field(default_factory=list)
    signals: List[Signal] = field(default_factory=list)
    why_now_score: float = 0.0
    why_now_strength: str = "none"  # none | weak | strong
    why_now_text: str = ""
    why_now_writer: str = ""
    rank: Optional[int] = None
    seats: List[Seat] = field(default_factory=list)
    single_threaded: bool = False
    extra_people: List[Person] = field(default_factory=list)  # a former champion who joined, people the assistant found
    actions: List[Action] = field(default_factory=list)
    scope_note: str = ""  # matched to a parent company, not the division the rep sells to
    headline: str = ""  # one line for the account list, built in code
    zoominfo_used: List[str] = field(default_factory=list)  # what ZoomInfo contributed, short labels
    gaps: List[Dict] = field(default_factory=list)  # where ZoomInfo fell short: {text, item}


@dataclass
class CallRecord:
    step: str
    tool: str
    mode: str
    request: str  # summary with no contact details
    status: str  # ok | not_in_plan | error | skipped_budget
    result_count: int = 0
    credits_estimated: int = 0
    credits_charged: int = 0
    latency_ms: int = 0
    note: str = ""


@dataclass
class Correction:
    correction_id: str
    record_type: str  # contact | company
    zoominfo_id: str
    outcome_code: str  # LEFT_COMPANY | BOUNCED | WRONG_PERSON | EMAIL_DOMAIN_MISMATCH | CONFIRMED
    field: str
    observed_value: str
    evidence: str
    observed_at: str
    source: str = "mirage_agent"


def to_dict(obj: Any) -> Any:
    if hasattr(obj, "__dataclass_fields__"):
        return asdict(obj)
    if isinstance(obj, list):
        return [to_dict(o) for o in obj]
    if isinstance(obj, dict):
        return {k: to_dict(v) for k, v in obj.items()}
    return obj
