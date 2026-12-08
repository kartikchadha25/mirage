"""Deterministic scoring. Code ranks accounts and places people in seats; Claude never does.

This is the seam where ZoomInfo's own decision models would plug in later.
"""
import re
from datetime import date
from typing import Dict, List, Optional, Tuple

from .models import (ACCOUNT_AMBIGUOUS, ACCOUNT_RESOLVED, ACCOUNT_UNRESOLVED, SIGNAL_INSUFFICIENT,
                     SIGNAL_VERIFIED, CompanyMatch, Signal)

LEVEL_RANK = {"C-Level": 1.0, "VP": 0.85, "Director": 0.7, "Manager": 0.5}
_STOP = {"inc", "llc", "ltd", "corp", "co", "the", "and", "&"}


# Entity resolution ---------------------------------------------------------
def _tokens(s: str) -> set:
    return {t for t in re.split(r"[^a-z0-9]+", s.lower()) if t and t not in _STOP}


def match_score(book_name: str, book_domain: str, cand: Dict) -> float:
    """ZoomInfo search returns no match score (zoominfo-improvements.md, R7), so we compute one."""
    if book_domain and cand.get("domain", "").lower() == book_domain.lower():
        return 0.98
    a, b = _tokens(book_name), _tokens(cand.get("name", ""))
    if not a or not b:
        return 0.0
    if a == b:
        return 0.9
    return round(0.9 * len(a & b) / len(a | b), 2)


def resolve(book_name: str, book_domain: str, rows: List[Dict]) -> Tuple[str, Optional[CompanyMatch], List[CompanyMatch]]:
    cands = sorted(
        (CompanyMatch(r["id"], r["name"], r.get("domain", ""), match_score(book_name, book_domain, r),
                      r.get("parent_name", ""), r.get("country", ""), r.get("city", ""),
                      r.get("employees")) for r in rows),
        key=lambda c: c.score, reverse=True)
    cands = [c for c in cands if c.score >= 0.5]
    if not cands:
        return ACCOUNT_UNRESOLVED, None, []
    best = cands[0]
    close = [c for c in cands[1:] if c.score >= best.score - 0.15]
    if best.score >= 0.85 and not close:
        return ACCOUNT_RESOLVED, best, cands[:3]
    # Weak single match, or two plausible companies (e.g. a parent and its subsidiary): a person picks.
    return ACCOUNT_AMBIGUOUS, None, cands[:3]


def scope_note(book_name: str, match: Optional[CompanyMatch]) -> str:
    """The book names a division (e.g. 'Meta Reality Labs') but the match is the whole company."""
    if not match or match.score < 0.95:  # only domain matches land on a parent silently
        return ""
    extra = _tokens(book_name) - _tokens(match.name)
    if not extra:
        return ""
    return (f"Matched to {match.name} as a whole. ZoomInfo has no separate record for "
            f"'{book_name}', so its signals and people cover all of {match.name}.")


# Signals -----------------------------------------------------------------------
def days_between(d: str, as_of: date) -> Optional[int]:
    try:
        return (as_of - date.fromisoformat(d[:10])).days
    except (TypeError, ValueError):
        return None


def recency_factor(d: str, as_of: date, cfg: Dict) -> Optional[float]:
    days = days_between(d, as_of)
    if days is None or days < 0:
        return None
    for band in cfg["recency"]:
        if days <= band["max_days"]:
            return band["factor"]
    return None  # outside the window


def intent_points(score: float, cfg: Dict) -> float:
    for band in ("high", "medium", "low"):
        if score >= cfg["intent"][band]["min_score"]:
            return cfg["intent"][band]["points"]
    return 0.0


def weigh_signal(sig: Signal, raw_points: float, as_of: date, cfg: Dict) -> Signal:
    factor = recency_factor(sig.date, as_of, cfg)
    if factor is None or raw_points <= 0:
        sig.state, sig.weight = SIGNAL_INSUFFICIENT, 0.0
    else:
        sig.state, sig.weight = SIGNAL_VERIFIED, round(raw_points * factor, 1)
    return sig


def why_now(signals: List[Signal], cfg: Dict) -> Tuple[float, str]:
    """Score = sum of verified signal weights, with only the strongest intent topic counted in full."""
    verified = [s for s in signals if s.state == SIGNAL_VERIFIED]
    intents = sorted((s for s in verified if s.kind == "intent"), key=lambda s: s.weight, reverse=True)
    score = 0.0
    if intents:
        score += intents[0].weight + cfg["intent"]["extra_topic_points"] * (len(intents) - 1)
    score += sum(s.weight for s in verified if s.kind != "intent")
    kinds = {s.kind for s in verified}
    if not verified:
        strength = "none"
    elif score >= cfg["strong_min_score"] and len(kinds) >= cfg["strong_min_kinds"]:
        strength = "strong"
    else:
        strength = "weak"  # one weak signal alone doesn't rank
    return round(score, 1), strength


# Seats -------------------------------------------------------------------------
def seat_fit(person: Dict, seat: Dict, recommended_ids: set, new_leader_ids: set) -> Tuple[float, str]:
    reasons = []
    level = LEVEL_RANK.get(person.get("level", ""), 0.3)
    score = 0.5 * level
    if person.get("department") in seat["departments"]:
        score += 0.2
        reasons.append(person["department"])
    title = person.get("title", "").lower()
    if any(k in title for k in seat["keywords"]):
        score += 0.3
        reasons.append("title match")
    if person["id"] in recommended_ids:
        score += 0.15
        reasons.append("ZoomInfo recommended")
    if person["id"] in new_leader_ids:
        score += 0.05
        reasons.append("new in role")
    acc = person.get("accuracy")  # ZoomInfo contactAccuracyScore (75-99), live search only
    if isinstance(acc, (int, float)) and acc >= 90:
        score += 0.05
        reasons.append(f"accuracy {int(acc)}")
    if person.get("has_email") is False:  # free hasEmail flag from live search. Keep the right person in the seat;
        reasons.append("no email on file")  # step 5 skips paying to enrich them.
    return round(min(score, 1.5), 2), ", ".join(reasons) or "level only"
