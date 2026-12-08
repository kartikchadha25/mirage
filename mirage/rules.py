"""Verification rules for people. A person reaches Verified only through enrichment.

Unverified candidate -> (enrich) -> Verified | Stale/Conflict
Unverified candidate -> (budget ran out) -> Budget-Held -> (rep approves credits) -> enrich
"""
from typing import Dict, Iterable, Optional

from .models import STALE, UNVERIFIED, VERIFIED, Person
from .privacy import email_domain, mask_email, mask_phone


def _same_org_domain(email_domain_: str, company_domains: Iterable[str]) -> bool:
    """True when the email domain is one of the company's domains or a subdomain of one (us.pg.com, pg.com)."""
    for d in company_domains:
        d = (d or "").lower().strip()
        if d and (email_domain_ == d or email_domain_.endswith("." + d) or d.endswith("." + email_domain_)):
            return True
    return False


def apply_enrichment(person: Person, result: Dict, expected_company_id: str,
                     expected_domain: str, known_domains: Iterable[str] = ()) -> Optional[str]:
    """Update the person from an enrich result. Returns an outcome code when ZoomInfo's
    record conflicts with itself (a correction worth sending back), else None.

    Raw email and phone are masked here and never stored.
    """
    status = result.get("match_status", "FULL_MATCH")
    person.credits_to_verify = 0
    if status == "OPT_OUT":
        person.state, person.contactable = VERIFIED, False
        person.state_reason = "Matched; person has opted out of contact"
        return None
    if status != "FULL_MATCH":
        person.state, person.state_reason = UNVERIFIED, f"Enrich returned {status}"
        return None

    person.email_masked = mask_email(result.get("email", ""))
    person.phone_masked = mask_phone(result.get("phone", ""))
    person.last_verified = result.get("last_verified", "")
    opt_out = result.get("opt_out")
    person.contactable = None if opt_out is None else (not opt_out)

    if result.get("company_id") and result["company_id"] != expected_company_id:
        person.state = STALE
        person.state_reason = "Enrich shows a different company than expected"
        return "COMPANY_MISMATCH"
    domain = email_domain(result.get("email", ""))
    company_domain = (result.get("company_domain") or expected_domain or "").lower()
    if domain and company_domain and not _same_org_domain(domain, [company_domain, *known_domains]):
        person.state = STALE
        person.state_reason = f"Email domain {domain} doesn't match the company domain {company_domain}"
        return "EMAIL_DOMAIN_MISMATCH"
    if not domain:
        person.state, person.state_reason = UNVERIFIED, "No email returned (may not be in plan)"
        return None
    person.state, person.state_reason = VERIFIED, (
        "Enriched: still at the company, email domain matches" if domain == company_domain or not company_domain
        else f"Enriched: still at the company; email domain {domain} is a known domain for {company_domain}")
    return None


EUROPE = {"Germany", "United Kingdom", "France", "Italy", "Spain", "Netherlands", "Ireland", "Sweden",
          "Poland", "Belgium", "Denmark", "Austria", "Switzerland", "Portugal", "Finland", "Norway"}
CONSENT_UNKNOWN = "Consent status unknown for a European contact: ask for an intro instead of a cold email"


def can_draft(person: Person) -> Optional[str]:
    """None if a draft is allowed, else the reason it's blocked."""
    if person.state != VERIFIED:
        return f"{person.state}: {person.state_reason}" if person.state_reason else person.state
    if person.contactable is False:
        return "Opted out of contact"
    if person.contactable is None and person.country in EUROPE:
        return CONSENT_UNKNOWN
    return None
