"""Guards for a shared, always-on demo link (SHARED_DEMO=1).

A public link runs on one ZoomInfo account and one AI key, so every visitor spends the same credits.
These rules keep that spend bounded without storing any ZoomInfo data:

- One account review per day per server process. Visitors who open the review see that run
  (it lives in memory only, like every run).
- A daily cap on credits spent after the review (Verify clicks, approved enrichments, picking a company).
- A daily cap on AI assistant questions.
- A credit floor: when the ZoomInfo balance falls below it, the app switches to the stand-in data,
  which needs no keys, and says so on screen.

Counters live in memory, so a restart (for example a free host waking up) resets them; the credit floor
is read from ZoomInfo's own balance, so it holds across restarts.
"""
import os
import threading
from dataclasses import replace
from datetime import date
from typing import Dict, Optional

LOCK = threading.Lock()


def enabled() -> bool:
    return os.environ.get("SHARED_DEMO", "").strip().lower() in ("1", "true", "yes")


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def paid_cap() -> int:
    return _int("DEMO_DAILY_PAID_CREDITS", 15)


def question_cap() -> int:
    return _int("DEMO_DAILY_QUESTIONS", 25)


def credit_floor() -> int:
    return _int("DEMO_CREDIT_FLOOR", 300)


class Guard:
    def __init__(self) -> None:
        self.day: Optional[date] = None
        self.paid = 0
        self.questions = 0
        self.balance: Optional[float] = None  # last ZoomInfo balance seen

    def _roll(self) -> None:
        today = date.today()
        if self.day != today:
            self.day, self.paid, self.questions = today, 0, 0

    def note_balance(self, client) -> None:
        bal = getattr(client, "credits_remaining", None)
        if bal is not None:
            self.balance = bal

    def below_floor(self) -> bool:
        return enabled() and self.balance is not None and self.balance < credit_floor()

    def settings(self, s):
        """Settings with the mode switched to stand-in once the live balance is below the floor."""
        if self.below_floor() and s.mode == "live":
            return replace(s, mode="standin")
        return s

    def check_paid(self) -> Optional[str]:
        if not enabled():
            return None
        self._roll()
        if self.paid >= paid_cap():
            return (f"This shared demo allows {paid_cap()} paid ZoomInfo credits a day after the review, "
                    "and today's are used. Free searches and today's review still work.")
        return None

    def add_paid(self, credits: float) -> None:
        if enabled():
            self._roll()
            self.paid += max(0, int(round(credits or 0)))

    def check_question(self) -> Optional[str]:
        if not enabled():
            return None
        self._roll()
        if self.questions >= question_cap():
            return (f"This shared demo answers {question_cap()} assistant questions a day, "
                    "and today's are used. The review, drafts and searches still work.")
        self.questions += 1
        return None

    def status(self) -> Dict:
        if not enabled():
            return {"shared": False}
        self._roll()
        return {"shared": True, "paid_left": max(0, paid_cap() - self.paid),
                "questions_left": max(0, question_cap() - self.questions),
                "below_floor": self.below_floor()}


GUARD = Guard()
