from datetime import date

import pytest

from mirage.book import load_book
from mirage.config import load_json
from mirage.engine import Run
from mirage.writer import TemplateWriter
from mirage.zoominfo.standin import StandInClient

AS_OF = date(2026, 12, 7)


@pytest.fixture
def make_run():
    accounts, contacts = load_book()

    def _make(budget=9, top_k=3, gated=None, writer=None, execute=True):
        run = Run(StandInClient(gated_tools=gated or []), accounts, contacts, load_json("seller.json"),
                  load_json("seats.json"), load_json("scoring.json"), budget=budget, top_k=top_k,
                  as_of=AS_OF, writer=writer or TemplateWriter())
        return run.execute() if execute else run

    return _make
