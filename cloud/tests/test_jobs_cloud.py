"""The background jobs on the shared cloud server: no reminder jobs (it has no shop tables), and retention that survives a broken step."""

import asyncio

from conftest import FakeLLM
from munshi_cloud import jobs
from munshi_cloud.api import ASSISTANT
from munshi_cloud.app import Settings, create_app


def _app(tmp_path, role):
    return create_app(Settings(db_path=str(tmp_path / f"{role}.sqlite"), role=role), llm=FakeLLM())


async def _run_loop_briefly(app, monkeypatch):
    calls = []

    async def fake_reminders(_app):
        calls.append("reminders")

    async def fake_weekly(_app):
        calls.append("weekly")

    async def fake_retention(_app):
        calls.append("retention")

    monkeypatch.setattr(jobs, "TICK_S", 0.01)
    monkeypatch.setattr(jobs, "send_due_reminders", fake_reminders)
    monkeypatch.setattr(jobs, "run_weekly_reminders", fake_weekly)
    monkeypatch.setattr(jobs, "run_retention", fake_retention)
    task = asyncio.create_task(jobs._loop(app))
    await asyncio.sleep(0.15)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    return calls


async def test_cloud_role_does_not_run_reminder_jobs(tmp_path, monkeypatch):
    calls = await _run_loop_briefly(_app(tmp_path, "cloud"), monkeypatch)
    assert "reminders" not in calls and "weekly" not in calls
    assert calls.count("retention") == 1              # once a day: not retried every tick


async def test_hub_role_still_runs_reminder_jobs(tmp_path, monkeypatch):
    calls = await _run_loop_briefly(_app(tmp_path, "hub"), monkeypatch)
    assert "reminders" in calls and "weekly" in calls


async def test_retention_continues_past_a_failing_step(tmp_path, monkeypatch):
    app = _app(tmp_path, "cloud")

    def broken(_days):
        raise RuntimeError("ORA-00942: table or view does not exist")

    monkeypatch.setattr(app[ASSISTANT].memory, "purge", broken)
    removed = await jobs.run_retention(app)
    assert removed["memories"] == -1                   # reported, not raised
    assert isinstance(removed["requests"], int) and removed["requests"] >= 0
    assert isinstance(removed["sessions"], int) and removed["sessions"] >= 0      # the steps after it still ran
    assert isinstance(removed["invites"], int) and removed["invites"] >= 0
