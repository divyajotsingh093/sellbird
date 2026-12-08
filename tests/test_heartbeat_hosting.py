"""The heartbeat's two hooks for a server that runs Sellbird for someone
else: its own brain transport, and a fixed number of cycles per run."""
import asyncio

import pytest
import pytest_asyncio

from sellbird.config import SellbirdConfig
from sellbird.state import StateManager
from tests.test_send_window import BASE, _Brain, _patch_heartbeat


@pytest_asyncio.fixture
async def state(tmp_path):
    s = StateManager(str(tmp_path / "s.db"))
    await s.init_db()
    return s


def _cfg():
    return SellbirdConfig(**BASE, channels={"email": {"provider": "gmail"}})


def _never_sleeps(monkeypatch, main_mod):
    async def sleep(seconds, event):
        raise AssertionError("a cycle-limited run must not sleep")
    monkeypatch.setattr(main_mod, "_interruptible_sleep", sleep)


@pytest.mark.asyncio
async def test_one_cycle_runs_and_returns_without_sleeping(state, monkeypatch):
    calls = []
    main_mod = _patch_heartbeat(monkeypatch, _cfg(), state, calls, asyncio.Event())
    monkeypatch.setattr(main_mod, "in_quiet_hours", lambda c: False)
    _never_sleeps(monkeypatch, main_mod)
    await asyncio.wait_for(main_mod.heartbeat(max_cycles=1), timeout=30)
    assert "replies" in calls


@pytest.mark.asyncio
async def test_a_quiet_hours_cycle_counts_and_returns(state, monkeypatch):
    calls = []
    main_mod = _patch_heartbeat(monkeypatch, _cfg(), state, calls, asyncio.Event())
    _never_sleeps(monkeypatch, main_mod)
    monkeypatch.setattr(main_mod, "sends_through_quiet_hours", lambda c: False)
    await asyncio.wait_for(main_mod.heartbeat(max_cycles=1), timeout=30)
    assert calls == []


@pytest.mark.asyncio
async def test_two_cycles_sleep_once_between_them(state, monkeypatch):
    calls, slept = [], []
    main_mod = _patch_heartbeat(monkeypatch, _cfg(), state, calls, asyncio.Event())
    monkeypatch.setattr(main_mod, "in_quiet_hours", lambda c: False)

    async def sleep(seconds, event):
        slept.append(seconds)
        return False
    monkeypatch.setattr(main_mod, "_interruptible_sleep", sleep)
    await asyncio.wait_for(main_mod.heartbeat(max_cycles=2), timeout=30)
    assert calls.count("replies") == 2 and len(slept) == 1


@pytest.mark.asyncio
async def test_max_cycles_below_one_is_refused(state, monkeypatch):
    main_mod = _patch_heartbeat(monkeypatch, _cfg(), state, [], asyncio.Event())
    with pytest.raises(ValueError):
        await main_mod.heartbeat(max_cycles=0)


@pytest.mark.asyncio
async def test_the_brain_gets_the_given_transport(state, monkeypatch):
    seen = []

    class Brain(_Brain):
        def __init__(self, state, config, transport=None):
            seen.append(transport)

    async def transport(prompt, *, agent, task, timeout, expect_json):
        return "{}"

    main_mod = _patch_heartbeat(monkeypatch, _cfg(), state, [], asyncio.Event())
    monkeypatch.setattr(main_mod, "Brain", Brain)
    _never_sleeps(monkeypatch, main_mod)
    await asyncio.wait_for(main_mod.heartbeat(brain_transport=transport, max_cycles=1), timeout=30)
    assert seen == [transport]
