"""Credit ledger: the cost preview, the hard budget, and the receipt of every call.

Rules it enforces:
- A paid call runs only if its estimated cost fits in what is left of the budget.
- Estimates are upper bounds. ZoomInfo doesn't charge again for records already
  under management (re-enriched within 12 months), so the charge can come in lower.
  The receipt shows both numbers.
"""
import time
from contextlib import contextmanager
from typing import Iterator, List

from .models import CallRecord


class BudgetExceeded(Exception):
    pass


class CreditLedger:
    def __init__(self, budget: int, mode: str):
        if budget < 0:
            raise ValueError("budget must be >= 0")
        self.budget = budget
        self.mode = mode
        self.calls: List[CallRecord] = []
        self.estimated_total = 0
        self.charged_total = 0

    @property
    def remaining(self) -> int:
        return self.budget - self.charged_total

    def can_afford(self, credits: int) -> bool:
        return credits <= self.remaining

    def raise_budget(self, extra: int) -> None:
        """Used when the rep approves extra credits for a Budget-Held person."""
        self.budget += max(0, extra)

    @contextmanager
    def call(self, step: str, tool: str, request: str, estimate: int = 0) -> Iterator[CallRecord]:
        """Wrap one ZoomInfo call. Refuses to start a paid call that doesn't fit."""
        if estimate > 0 and not self.can_afford(estimate):
            rec = CallRecord(step, tool, self.mode, request, "skipped_budget",
                             credits_estimated=estimate,
                             note=f"needs {estimate}, {self.remaining} left")
            self.calls.append(rec)
            raise BudgetExceeded(rec.note)
        rec = CallRecord(step, tool, self.mode, request, "ok", credits_estimated=estimate)
        start = time.perf_counter()
        try:
            yield rec
        finally:
            rec.latency_ms = int((time.perf_counter() - start) * 1000)
            if rec.credits_charged > estimate and estimate > 0:
                rec.note = (rec.note + " charged more than estimated").strip()
            self.estimated_total += estimate
            self.charged_total += rec.credits_charged
            self.calls.append(rec)

    def summary(self) -> dict:
        return {
            "budget": self.budget,
            "estimated": self.estimated_total,
            "charged": self.charged_total,
            "remaining": self.remaining,
            "calls": len(self.calls),
            "paid_calls": sum(1 for c in self.calls if c.credits_estimated > 0),
            "not_in_plan": sum(1 for c in self.calls if c.status == "not_in_plan"),
            "skipped_for_budget": sum(1 for c in self.calls if c.status == "skipped_budget"),
        }
