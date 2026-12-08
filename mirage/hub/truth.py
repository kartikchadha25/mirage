"""Bet 3, the agent truth network: what agents learn on every send goes back to ZoomInfo's record.

Real in this prototype: the corrections themselves. Each comes from something an agent saw (an enrichment that
conflicts with itself, a bounce, a reply from the wrong person) and carries the record ID, the field and the
outcome code. Simulated, and labeled on screen: how many other customers' agents saw the same thing, the record
update, and the credits returned. Those need ZoomInfo's side.
"""
import hashlib
from typing import Dict, List

FIX_CODES = {"BOUNCED", "WRONG_PERSON", "LEFT_COMPANY", "EMAIL_DOMAIN_MISMATCH", "COMPANY_MISMATCH"}
LABELS = {
    "BOUNCED": "Email bounced", "WRONG_PERSON": "Wrong person replied", "LEFT_COMPANY": "Left the company",
    "EMAIL_DOMAIN_MISMATCH": "Email at another company's domain", "COMPANY_MISMATCH": "Enrich shows another company",
    "CONFIRMED": "Confirmed by a delivered email or reply",
    "CONFIRMED_JOB_CHANGE": "Job change confirmed by the agent",
}


def _others(key: str) -> int:
    """Stand-in for 'how many other customers' agents reported the same thing' (0 to 3), stable per record."""
    return int(hashlib.sha1(key.encode()).hexdigest(), 16) % 4


def network(corrections: List[Dict]) -> Dict:
    rows = []
    for c in corrections:
        code = c["outcome_code"]
        fix = code in FIX_CODES
        others = _others(f"{c['zoominfo_id']}:{code}")
        accepted = fix and others >= 1
        rows.append({
            "correction_id": c["correction_id"], "agent": c.get("agent", "review"), "record_type": c["record_type"],
            "record_id": c["zoominfo_id"], "field": c["field"], "outcome": code, "label": LABELS.get(code, code),
            "evidence": c["evidence"], "observed_at": c["observed_at"],
            "corroborated_by": others,
            "status": ("Record updated" if accepted else "Waiting for a second source") if fix else "Marked fresh",
            "credits_back": 1 if accepted else 0,
            "payload": {"record_id": c["zoominfo_id"], "record_type": c["record_type"], "field": c["field"],
                        "outcome": code, "observed_at": c["observed_at"], "evidence": c["evidence"]},
        })
    fixes = [r for r in rows if r["outcome"] in FIX_CODES]
    return {
        "rows": rows,
        "summary": {
            "submitted": len(rows),
            "fixes": len(fixes),
            "confirmations": len(rows) - len(fixes),
            "updated": sum(1 for r in fixes if r["status"] == "Record updated"),
            "credits_back": sum(r["credits_back"] for r in rows),
        },
    }
