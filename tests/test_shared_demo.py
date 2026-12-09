"""The shared demo link's guards: one review a day, daily caps, and the credit floor (stand-in data, no network)."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from mirage import server, shared_demo
from mirage.config import Settings


@pytest.fixture
def shared(monkeypatch):
    monkeypatch.setenv("ZOOMINFO_MODE", "standin")
    monkeypatch.setenv("AI_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("SHARED_DEMO", "1")
    monkeypatch.setenv("DEMO_DAILY_QUESTIONS", "2")
    monkeypatch.setenv("DEMO_DAILY_PAID_CREDITS", "2")
    guard = shared_demo.Guard()
    monkeypatch.setattr(server, "GUARD", guard)
    monkeypatch.setitem(server.STATE, "latest_run", None)
    monkeypatch.setitem(server.STATE, "latest_day", None)
    monkeypatch.setitem(server.STATE, "workspace", None)
    monkeypatch.setitem(server.STATE, "review_status", "idle")
    monkeypatch.setitem(server.STATE, "hub", None)
    return TestClient(server.app), guard


def test_visitors_share_one_review_a_day(shared):
    client, _ = shared
    first = client.post("/api/runs", json={"budget": 50}).json()
    second = client.post("/api/runs", json={"budget": 50}).json()
    assert first["run_id"] == second["run_id"]
    assert client.get("/api/config").json()["shared_demo"]["shared"] is True


def test_question_cap(shared):
    client, _ = shared
    rid = client.post("/api/runs", json={}).json()["run_id"]
    for _ in range(2):
        assert client.post(f"/api/runs/{rid}/ask", json={"question": "Why is Fanatics on this week's list?"}).status_code == 200
    blocked = client.post(f"/api/runs/{rid}/ask", json={"question": "Why is Fanatics on this week's list?"})
    assert blocked.status_code == 429 and "questions a day" in blocked.json()["detail"]


def test_paid_cap_blocks_after_the_daily_credits(shared):
    client, guard = shared
    rid = client.post("/api/runs", json={}).json()["run_id"]
    assert client.post(f"/api/runs/{rid}/approve-credits", json={"person_id": "zi-p-422"}).status_code == 200
    guard.add_paid(1)  # second credit of the day
    blocked = client.post(f"/api/runs/{rid}/approve-credits", json={"person_id": "zi-p-422"})
    assert blocked.status_code == 429 and "paid ZoomInfo credits a day" in blocked.json()["detail"]


def test_balance_below_floor_switches_to_standin(monkeypatch):
    monkeypatch.setenv("SHARED_DEMO", "1")
    monkeypatch.setenv("DEMO_CREDIT_FLOOR", "300")
    guard = shared_demo.Guard()
    live = Settings(mode="live")
    assert guard.settings(live).mode == "live"
    guard.note_balance(SimpleNamespace(credits_remaining=299))
    assert guard.settings(live).mode == "standin"


def test_guards_are_off_without_shared_demo(monkeypatch):
    monkeypatch.delenv("SHARED_DEMO", raising=False)
    guard = shared_demo.Guard()
    guard.note_balance(SimpleNamespace(credits_remaining=1))
    assert guard.settings(Settings(mode="live")).mode == "live"
    assert guard.check_paid() is None and guard.check_question() is None


def test_a_failed_review_is_not_shared(shared, monkeypatch):
    client, _ = shared
    first = client.post("/api/runs", json={}).json()
    run = server.RUNS[first["run_id"]]
    real = run.to_dict

    def failed():
        out = real()
        out["metrics"]["resolved"] = 0
        return out
    monkeypatch.setattr(run, "to_dict", failed)
    assert client.post("/api/runs", json={}).json()["run_id"] != first["run_id"]


def test_review_starts_when_the_server_wakes(shared):
    import time
    _, _ = shared
    with TestClient(server.app) as client:  # runs the startup hook
        for _ in range(50):
            ws = client.get("/api/workspace").json()
            if ws["review_status"] != "running":
                break
            time.sleep(0.1)
        assert ws["review_status"] == "ready" and ws["latest_run"]


def test_a_server_kept_awake_rolls_over_to_a_new_day(shared):
    import time
    from datetime import date, timedelta
    client, _ = shared
    first = client.post("/api/runs", json={}).json()["run_id"]
    server.STATE["review_status"] = "ready"
    server.STATE["latest_day"] = date.today() - timedelta(days=1)  # pretend the review is from yesterday
    client.get("/api/config")  # an uptime ping
    for _ in range(50):
        ws = client.get("/api/workspace").json()
        if ws["review_status"] == "ready" and ws["latest_run"] != first:
            break
        time.sleep(0.1)
    assert ws["latest_run"] != first and server.STATE["latest_day"] == date.today()


def test_shared_link_runs_the_hub_with_the_daily_review(shared):
    client, guard = shared
    assert client.get("/api/hub").json()["ran"] is False
    first = client.post("/api/hub/run").json()
    assert first["ran"] and first["proposals"]
    again = client.post("/api/hub/run").json()
    assert again["review_run"] == first["review_run"]  # one run a day, shared
    # the shared link opens where the demo video ends: a decision made, emails sent, a buyer accepted
    assert len(first["decisions"]) == 1
    assert any(p["outcome"] for p in first["proposals"])
    assert any(r.get("revealed") for r in first["exchange"])
    client.post("/api/hub/decide", json={"name": "Nike"})
    client.post("/api/hub/decide", json={"name": "Fanatics"})
    blocked = client.post("/api/hub/decide", json={"name": "Walmart"})
    assert blocked.status_code == 429  # decisions count against the daily question cap
