"""Unit tests for the mods' storage facade (botforge-services#375, R8's seam)."""

from __future__ import annotations

from typing import Any

import pytest

from botforge.core.services.mod_storage import ModStateCache, ModStorage


class FakeCollection:
    """An in-memory collection handle."""

    def __init__(self) -> None:
        self.docs: dict[str, dict[str, Any]] = {}

    async def delete_many(self, query: dict[str, Any]) -> Any:
        """Delete every matching document; return the count result."""

        class _Result:
            deleted_count = len(self.docs)

        self.docs = {}
        return _Result()


class FakeDatabase:
    """An in-memory database keyed by collection id."""

    def __init__(self) -> None:
        self.collections: dict[str, FakeCollection] = {}

    def __getitem__(self, name: str) -> FakeCollection:
        if name not in self.collections:
            self.collections[name] = FakeCollection()
        return self.collections[name]

    async def list_collection_names(self) -> list[str]:
        """Return every existing collection id."""
        return sorted(self.collections)


class FakeState:
    """An in-memory state store."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        """Return one value (None when unset)."""
        return self.store.get(key)

    async def set(self, key: str, value: str, ttl: int | None = None) -> bool:
        """Set one value; the TTL is ignored by the fake."""
        self.store[key] = value
        return True

    async def delete(self, key: str) -> bool:
        """Delete one value; unknown keys are a no-op."""
        return self.store.pop(key, None) is not None

    async def increment(self, key: str, window: int | None = None) -> int:
        """Increment one counter."""
        value = int(self.store.get(key, "0")) + 1
        self.store[key] = str(value)
        return value


def test_collections_are_namespaced_under_the_mod() -> None:
    """A mod's collection is prefixed with its id — no collision possible."""
    storage = ModStorage(FakeDatabase(), "kingdoms")
    assert storage.collection_id("realms") == "kingdoms:realms"
    handle = storage.collection("realms")
    assert handle is storage.collection("realms")


def test_collection_names_are_validated() -> None:
    """A name with a prefix attempt or a dot is refused loudly."""
    storage = ModStorage(FakeDatabase(), "kingdoms")
    with pytest.raises(ValueError, match="slug"):
        storage.collection("kingdoms:realms")
    with pytest.raises(ValueError, match="slug"):
        storage.collection("Not-A-Slug")


async def test_wipe_deletes_only_the_mods_namespace() -> None:
    """The per-mod wipe is surgical: the prefix, nothing else."""
    db = FakeDatabase()
    db["kingdoms:realms"].docs = {"a": {}, "b": {}}
    db["kingdoms:attacks"].docs = {"c": {}}
    db["ladder:matches"].docs = {"d": {}}
    db["channels"].docs = {"e": {}}
    storage = ModStorage(db, "kingdoms")
    assert await storage.wipe() == 3
    assert db["ladder:matches"].docs == {"d": {}}
    assert db["channels"].docs == {"e": {}}


async def test_wipe_report_counts_each_collection_no_survivors() -> None:
    """reset-mod-data (Drasah 10/12): the nuke data step empties the
    mod own collections and REPORTS each count — while never touching
    anything outside the mod namespace."""
    db = FakeDatabase()
    db["kingdom:kingdoms_kingdoms"].docs = {"hen": {}, "aegis": {}}
    db["kingdom:kingdoms_lords"].docs = {"l1": {}}
    db["kingdom:kingdoms_realms"].docs = {"r1": {}}
    db["channels"].docs = {"e": {}}
    db["ladder:matches"].docs = {"d": {}}
    storage = ModStorage(db, "kingdom")
    report = await storage.wipe_report()
    assert report == {
        "kingdom:kingdoms_kingdoms": 2,
        "kingdom:kingdoms_lords": 1,
        "kingdom:kingdoms_realms": 1,
    }
    assert db["kingdom:kingdoms_kingdoms"].docs == {}
    assert db["kingdom:kingdoms_lords"].docs == {}
    assert db["kingdom:kingdoms_realms"].docs == {}
    # rien hors namespace mod, jamais
    assert db["channels"].docs == {"e": {}}
    assert db["ladder:matches"].docs == {"d": {}}


async def test_purge_scope_deletes_the_mod_scope_and_reports_loudly() -> None:
    """StateService.purge_scope: the mod:<mod>: scope dies, and a store
    without prefix support reports -1 (loud, never silent)."""
    from botforge.core.services.state import StateService

    class FakePrefixStore(FakeState):
        async def delete_prefix(self, prefix: str) -> int:
            keys = [k for k in self.store if k.startswith(prefix)]
            for key in keys:
                self.store.pop(key, None)
            return len(keys)

    store = FakePrefixStore()
    store.store = {
        "botforge:mod:kingdom:1556380699282636850:beta": "{}",
        "botforge:mod:kingdom:other:beta": "{}",
        "botforge:mod:other:beta": "{}",
    }
    service = StateService(store)  # type: ignore[arg-type]
    assert await service.purge_scope("mod:kingdom") == 1
    assert "botforge:mod:other:beta" in store.store
    assert "botforge:mod:kingdom:other:beta" not in store.store
    # a store without delete_prefix reports -1 — the miss surfaces
    bare = StateService(FakeState())  # type: ignore[arg-type]
    assert await bare.purge_scope("mod:kingdom") == -1


class FakeStateService:
    """A StateService double over the fake store (scoped, JSON like the real one)."""

    def __init__(self, store: FakeState) -> None:
        self._store = store

    async def get_state(self, scope: str, key: str) -> dict[str, Any] | None:
        """Read one scoped entry (None when unset)."""
        raw = self._store.store.get(f"{scope}:{key}")
        return {"value": raw} if raw is not None else None

    async def set_state(self, scope: str, key: str, value: dict[str, Any], ttl: int | None = None) -> bool:
        """Write one scoped entry."""
        self._store.store[f"{scope}:{key}"] = str(value)
        return True

    async def delete_state(self, scope: str, key: str) -> bool:
        """Delete one scoped entry."""
        return self._store.store.pop(f"{scope}:{key}", None) is not None


async def test_state_cache_is_mod_scoped() -> None:
    """A mod's state entries ride the mod:<id>: scope — never the core's."""
    cache = ModStateCache(FakeStateService(FakeState()), "kingdoms")  # type: ignore[arg-type]
    assert cache.scope == "mod:kingdoms"
    await cache.set("beta", {"started": True})
    assert await cache.get("beta") == {"value": "{'started': True}"}
    assert await cache.delete("beta") is True
    assert await cache.get("beta") is None
