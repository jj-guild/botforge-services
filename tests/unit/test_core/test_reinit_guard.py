"""The reinit guard freezes a guild's healing during a console REINIT.

The live bot keeps serving the guild while the headless console runs
nuke → reset-data → install → ensure-tree; without the guard the
healing cadences re-create the nuked surfaces and race the install
(duplicated channels and pins — the 2026-12-05 merlin incident). The
guard arms before the nuke, clears when the chain ends, and the TTL is
the crashed-run backstop.
"""

from __future__ import annotations

import asyncio
from typing import Any

from botforge.core.services import reinit_guard
from botforge.core.services.reinit_guard import (
    clear_reinit_guard,
    reinit_in_progress,
    set_reinit_guard,
)


class _MemoryStore:
    """The RedisStateStore seam, in memory (set/get/delete)."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    async def set(self, key: str, value: str, ttl: int | None = None, only_if_absent: bool = False) -> bool:
        self.values[key] = value
        return True

    async def delete(self, key: str) -> bool:
        return self.values.pop(key, None) is not None

    async def get(self, key: str) -> str | None:
        return self.values.get(key)


class _BrokenStore:
    """The redis-down seam: every call raises."""

    async def set(self, key: str, value: str, ttl: int | None = None, only_if_absent: bool = False) -> bool:
        raise RuntimeError("redis down")

    async def delete(self, key: str) -> bool:
        raise RuntimeError("redis down")

    async def get(self, key: str) -> str | None:
        raise RuntimeError("redis down")


def _install_store(monkeypatch: Any, store: Any) -> None:
    import botforge.core.services.state as state_module

    monkeypatch.setattr(state_module, "RedisStateStore", lambda *a, **k: store)


class TestReinitGuard:
    def test_the_guard_freezes_and_releases(self, monkeypatch: Any) -> None:
        store = _MemoryStore()
        _install_store(monkeypatch, store)
        guild = "1556420786720473178"

        async def scenario() -> None:
            assert not await reinit_in_progress(guild)
            assert await set_reinit_guard(guild) is True
            assert await reinit_in_progress(guild)
            await clear_reinit_guard(guild)
            assert not await reinit_in_progress(guild)

        asyncio.run(scenario())

    def test_redis_down_degrades_to_not_frozen(self, monkeypatch: Any) -> None:
        _install_store(monkeypatch, _BrokenStore())
        guild = "42"

        async def scenario() -> None:
            assert await set_reinit_guard(guild) is False
            assert await reinit_in_progress(guild) is False
            await clear_reinit_guard(guild)

        asyncio.run(scenario())

    def test_the_guard_is_per_guild(self, monkeypatch: Any) -> None:
        store = _MemoryStore()
        _install_store(monkeypatch, store)

        async def scenario() -> None:
            await set_reinit_guard("1")
            assert await reinit_in_progress("1")
            assert not await reinit_in_progress("2")

        asyncio.run(scenario())

    def test_the_module_exports_the_seam(self) -> None:
        assert reinit_guard.__all__ == ["clear_reinit_guard", "reinit_in_progress", "set_reinit_guard"]
