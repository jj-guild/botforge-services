"""provision-lease-v1 — one writer per guild, across every process."""

from __future__ import annotations

from typing import Any

import pytest

from botforge.core.services import provision_lease
from botforge.core.services.provision_lease import (
    acquire_provision_lease,
    release_provision_lease,
)


class _Harness:
    """A controllable StateService: the tests drive acquire/release."""

    def __init__(self, results: list[str | None] | None = None) -> None:
        self.results = list(results or ["tok-1"])
        self.released: list[str] = []

    async def acquire_lock(self, scope: str, key: str, ttl: int = 30) -> str | None:
        del scope, key, ttl
        if not self.results:
            return None
        return self.results.pop(0)

    async def release_lock(self, scope: str, key: str, token: str) -> bool:
        del scope, key
        self.released.append(token)
        return True


def _wire(monkeypatch: Any, harness: _Harness) -> None:
    from botforge.core.services.state import StateService

    monkeypatch.setattr(StateService, "acquire_lock", harness.acquire_lock)
    monkeypatch.setattr(StateService, "release_lock", harness.release_lock)
    provision_lease._HELD.clear()


@pytest.mark.asyncio
async def test_the_lease_is_reentrant_within_its_holder(monkeypatch: Any) -> None:
    """A transaction wraps its whole chain — the inner calls reuse the
    token and only the outermost release frees Redis."""
    harness = _Harness(["tok-1"])
    _wire(monkeypatch, harness)
    outer = await acquire_provision_lease("1", "console:discord-init", wait=False)
    inner = await acquire_provision_lease("1", "console:install", wait=False)
    assert outer == inner == "tok-1"
    await release_provision_lease("1", outer)
    assert harness.released == []  # the depth still holds
    await release_provision_lease("1", inner)
    assert harness.released == ["tok-1"]


@pytest.mark.asyncio
async def test_a_cadence_skips_when_another_writer_holds_the_guild(monkeypatch: Any) -> None:
    """wait=False on a busy guild returns None — the cadence skips,
    it never queues (the next pass converges)."""
    _wire(monkeypatch, _Harness([None]))
    token = await acquire_provision_lease("2", "provision:mod:kingdom", wait=False)
    assert token is None


@pytest.mark.asyncio
async def test_redis_down_degrades_never_blocks(monkeypatch: Any) -> None:
    """A failed acquire returns the UNLEASED sentinel — the caller
    proceeds (loudly) and the release is a no-op."""
    class _Down(_Harness):
        async def acquire_lock(self, scope: str, key: str, ttl: int = 30) -> str | None:
            raise RuntimeError("redis down")

    _wire(monkeypatch, _Down())
    token = await acquire_provision_lease("3", "provision:all", wait=False)
    assert token == ""
    await release_provision_lease("3", token)  # a no-op, no raise


@pytest.mark.asyncio
async def test_a_waiter_takes_the_lease_when_the_holder_frees_it(monkeypatch: Any) -> None:
    """wait=True loops until the token is free (the retry delay is
    patched to zero — no real sleeping in the test)."""
    monkeypatch.setattr(provision_lease, "_RETRY_DELAY", 0.0)
    _wire(monkeypatch, _Harness([None, None, "tok-2"]))
    token = await acquire_provision_lease("4", "provision:all", wait=True, timeout=5.0)
    assert token == "tok-2"
    await release_provision_lease("4", token)