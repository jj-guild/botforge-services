"""Unit tests for the tournament registry core (D-PONG-038/051, part A)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from botforge.core.services.tournament_registry import (
    ROSTER_STATE_CANDIDATE,
    ROSTER_STATE_DEPARTED,
    ROSTER_STATE_ENROLLED,
    ROSTER_STATE_WAITLIST,
    TRANSITIONS,
    TournamentNotFoundError,
    TournamentStateError,
    build_tournament_registry,
    tournament_seed,
)


class MemoryCursor:
    """In-memory Mongo-like cursor with chained sorts."""

    def __init__(self, items: list[dict[str, Any]]) -> None:
        self._items = items

    def sort(self, key: Any, direction: int = 1) -> MemoryCursor:
        specs = key if isinstance(key, list) else [(key, direction)]
        for field, sort_dir in reversed(specs):
            self._items.sort(key=lambda doc, field=field: doc.get(field), reverse=sort_dir == -1)
        return self

    def __aiter__(self) -> MemoryCursor:
        return self

    async def __anext__(self) -> dict[str, Any]:
        if not self._items:
            raise StopAsyncIteration
        return self._items.pop(0)


class MemoryCollection:
    """In-memory Mongo-like collection."""

    def __init__(self) -> None:
        self.docs: dict[str, dict[str, Any]] = {}

    def _matches(self, doc: dict[str, Any], filter: dict[str, Any]) -> bool:
        return all(doc.get(k) == v for k, v in filter.items())

    async def replace_one(self, filter: dict[str, Any], document: dict[str, Any], upsert: bool = False) -> None:
        self.docs[str(filter["_id"])] = dict(document)

    async def find_one(self, filter: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.docs.values():
            if self._matches(doc, filter):
                return dict(doc)
        return None

    def find(self, filter: dict[str, Any]) -> MemoryCursor:
        return MemoryCursor([dict(d) for d in self.docs.values() if self._matches(d, filter)])

    async def delete_one(self, filter: dict[str, Any]) -> Any:
        removed = self.docs.pop(str(filter["_id"]), None)
        return SimpleNamespace(deleted_count=1 if removed is not None else 0)

    async def delete_many(self, filter: dict[str, Any]) -> Any:
        keys = [key for key, doc in self.docs.items() if self._matches(doc, filter)]
        for key in keys:
            del self.docs[key]
        return SimpleNamespace(deleted_count=len(keys))


class MemoryDatabase:
    """Mongo-like database returning per-name collections."""

    def __init__(self) -> None:
        self.collections: dict[str, MemoryCollection] = {}

    def __getitem__(self, name: str) -> MemoryCollection:
        if name not in self.collections:
            self.collections[name] = MemoryCollection()
        return self.collections[name]


class FakeAudit:
    """Audit seam collecting every record."""

    def __init__(self) -> None:
        self.lines: list[tuple[str, dict[str, Any]]] = []

    async def record(self, action: str, payload: dict[str, Any]) -> None:
        self.lines.append((action, dict(payload)))


class FakeEvents:
    """Events seam collecting every intent."""

    def __init__(self) -> None:
        self.intents: list[tuple[str, dict[str, Any]]] = []

    async def emit(self, intent: str, payload: dict[str, Any]) -> None:
        self.intents.append((intent, dict(payload)))


class FakeRefresh:
    """Profile refresh seam recording the refresh moments."""

    def __init__(self, updates: dict[str, dict[str, Any]] | None = None) -> None:
        self.updates = updates or {}
        self.calls: list[tuple[str, int]] = []

    async def refresh(self, entry: dict[str, Any], now: int) -> dict[str, Any] | None:
        self.calls.append((str(entry["discord_id"]), now))
        return self.updates.get(str(entry["discord_id"]))


def build(
    guild_id: str = "123", refresh: Any | None = None
) -> tuple[Any, MemoryDatabase, FakeAudit, FakeEvents]:
    """Build a wired registry with recording seams."""
    audit, events = FakeAudit(), FakeEvents()
    database = MemoryDatabase()
    registry = build_tournament_registry(
        guild_id=guild_id, database=database, audit=audit, events=events, profile_refresh=refresh
    )
    return registry, database, audit, events


async def create_published(guild_id: str = "123", tournament_type: str = "pong") -> tuple[Any, dict[str, Any]]:
    """Create a published (open) tournament on its own wired registry."""
    registry, _, _, _ = build(guild_id)
    tournament = await registry.create_tournament(
        tournament_type=tournament_type, name="Winter Cup", locale="fr", now=1_000
    )
    return registry, await registry.transition(tournament["_id"], "publish", now=2_000)


async def add_player(registry: Any, tournament_id: str, discord_id: str, elo: int, now: int) -> Any:
    """Add one candidate with a plain profile."""
    return await registry.add_candidate(
        tournament_id,
        discord_id=discord_id,
        display_name=f"player {discord_id}",
        profile={"current_elo": elo, "max_elo": elo + 50},
        now=now,
    )


# --- ids and storage scope --------------------------------------------------


async def test_storage_namespaced_under_the_scope() -> None:
    registry, database, _, _ = build()
    assert registry.scope == "tournament:123"
    tournament = await registry.create_tournament(tournament_type="pong", name="Cup", locale="fr", now=1)
    assert set(database.collections) == {"tournament:123:tournaments"}
    assert tournament["_id"] in database.collections["tournament:123:tournaments"].docs


# --- machine ----------------------------------------------------------------


async def test_create_tournament_builds_the_visible_id() -> None:
    registry, _, audit, _ = build()
    tournament = await registry.create_tournament(tournament_type="pong", name="Winter Cup", locale="fr", now=1_000)
    assert tournament["_id"] == "tournament:123:pong:1"
    assert tournament["state"] == "draft"
    assert tournament["locale"] == "fr"
    assert tournament["state_history"] == [{"state": "draft", "at": 1_000}]
    assert audit.lines[0] == (
        "tournament.create",
        {"tournament_id": "tournament:123:pong:1", "type": "pong", "name": "Winter Cup"},
    )


async def test_create_tournament_index_increments_per_type() -> None:
    registry, _, _, _ = build()
    first = await registry.create_tournament(tournament_type="pong", name="A", locale="fr", now=1)
    second = await registry.create_tournament(tournament_type="pong", name="B", locale="fr", now=2)
    bracket = await registry.create_tournament(tournament_type="bracket", name="C", locale="fr", now=3)
    assert (first["_id"], second["_id"], bracket["_id"]) == (
        "tournament:123:pong:1",
        "tournament:123:pong:2",
        "tournament:123:bracket:1",
    )


async def test_create_tournament_carries_the_origin_flag() -> None:
    """The tournament's ORIGIN is fixed at birth (2026-12-21, the
    owner's incident report): a tester-born creation carries the flag,
    a prod-born one does not, and the reconfigure's rename never
    rewrites it - the cleanup door reads the birth flag alone, so the
    test data can never wipe a prod tournament again."""
    registry, _, _, _ = build()
    tester = await registry.create_tournament(
        tournament_type="pong", name="Test", locale="fr", now=1, from_tester=True
    )
    prod = await registry.create_tournament(tournament_type="pong", name="Cup", locale="fr", now=2)
    assert tester["from_tester"] is True
    assert prod["from_tester"] is False
    renamed = await registry.rename_tournament(tester["_id"], name="Renamed", locale="en", now=3)
    assert renamed["from_tester"] is True, "the origin survives the reconfigure's rename"


async def test_transition_walks_the_whole_machine() -> None:
    registry, _, _, _ = build()
    tournament = await registry.create_tournament(tournament_type="pong", name="Cup", locale="fr", now=1_000)
    tid = tournament["_id"]
    stamps = {
        "publish": 2_000,
        "open_enrollment": 3_000,
        "start": 4_000,
        "close": 5_000,
        "finalize": 6_000,
        "purge": 7_000,
    }
    for action, at in stamps.items():
        tournament = await registry.transition(tid, action, now=at)
    assert tournament["state"] == "purged"
    assert tournament["published_at"] == 2_000
    assert tournament["started_at"] == 4_000
    assert tournament["purged_at"] == 7_000
    assert [entry["state"] for entry in tournament["state_history"]] == [
        "draft",
        "open",
        "enrolling",
        "running",
        "closing",
        "closed",
        "purged",
    ]


async def test_transition_rejects_a_wrong_state() -> None:
    registry, _, _, _ = build()
    tournament = await registry.create_tournament(tournament_type="pong", name="Cup", locale="fr", now=1_000)
    with pytest.raises(TournamentStateError):
        await registry.transition(tournament["_id"], "start", now=2_000)


async def test_transition_rejects_an_unknown_action() -> None:
    registry, _, _, _ = build()
    tournament = await registry.create_tournament(tournament_type="pong", name="Cup", locale="fr", now=1_000)
    with pytest.raises(ValueError, match="unknown tournament action"):
        await registry.transition(tournament["_id"], "teleport", now=2_000)


async def test_transition_on_an_unknown_tournament_fails_loudly() -> None:
    registry, _, _, _ = build()
    with pytest.raises(TournamentNotFoundError):
        await registry.transition("tournament:123:pong:9", "publish", now=1_000)


def test_the_machine_covers_the_seven_states() -> None:
    assert TRANSITIONS["start"] == ("enrolling", "running")
    assert TRANSITIONS["purge"] == ("closed", "purged")


async def test_delete_tournament_only_in_draft() -> None:
    registry, _, _, _ = build()
    tournament = await registry.create_tournament(tournament_type="pong", name="Cup", locale="fr", now=1_000)
    await registry.transition(tournament["_id"], "publish", now=2_000)
    with pytest.raises(TournamentStateError):
        await registry.delete_tournament(tournament["_id"])


# --- roster -----------------------------------------------------------------


async def test_add_candidate_needs_an_open_enrollment() -> None:
    registry, _, _, _ = build()
    tournament = await registry.create_tournament(tournament_type="pong", name="Cup", locale="fr", now=1_000)
    with pytest.raises(TournamentStateError):
        await add_player(registry, tournament["_id"], "u1", 1200, now=1_100)


async def test_roster_entry_is_unique_per_player() -> None:
    registry, tournament = await create_published()
    await add_player(registry, tournament["_id"], "u1", 1200, now=2_100)
    with pytest.raises(ValueError, match="already holds"):
        await add_player(registry, tournament["_id"], "u1", 1300, now=2_200)


async def test_a_departed_player_may_reapply() -> None:
    registry, tournament = await create_published()
    await add_player(registry, tournament["_id"], "u1", 1200, now=2_100)
    await registry.enroll(tournament["_id"], "u1", now=2_200)
    departed = await registry.depart(tournament["_id"], "u1", now=2_300)
    assert departed["state"] == ROSTER_STATE_DEPARTED
    reopened = await add_player(registry, tournament["_id"], "u1", 1200, now=2_400)
    assert reopened["state"] == ROSTER_STATE_CANDIDATE
    assert reopened["_id"] == "tournament:123:pong:1:u1"


async def test_roster_moves_validate_their_from_states() -> None:
    registry, tournament = await create_published()
    await add_player(registry, tournament["_id"], "u1", 1200, now=2_100)
    await add_player(registry, tournament["_id"], "u2", 1300, now=2_110)
    enrolled = await registry.enroll(tournament["_id"], "u1", now=2_200)
    waitlisted = await registry.waitlist(tournament["_id"], "u2", now=2_210)
    assert enrolled["state"] == ROSTER_STATE_ENROLLED
    assert waitlisted["state"] == ROSTER_STATE_WAITLIST
    pulled = await registry.enroll(tournament["_id"], "u2", now=2_220)
    assert pulled["state"] == ROSTER_STATE_ENROLLED
    with pytest.raises(TournamentStateError):
        await registry.waitlist(tournament["_id"], "u1", now=2_230)
    with pytest.raises(TournamentStateError):
        await registry.enroll(tournament["_id"], "u1", now=2_240)


async def test_roster_move_on_an_unknown_player_fails_loudly() -> None:
    registry, tournament = await create_published()
    with pytest.raises(TournamentNotFoundError):
        await registry.enroll(tournament["_id"], "ghost", now=2_100)


async def test_roster_lists_by_state() -> None:
    registry, tournament = await create_published()
    await add_player(registry, tournament["_id"], "u1", 1200, now=2_100)
    await add_player(registry, tournament["_id"], "u2", 1300, now=2_110)
    await registry.enroll(tournament["_id"], "u1", now=2_200)
    enrolled = await registry.roster(tournament["_id"], state=ROSTER_STATE_ENROLLED)
    candidates = await registry.roster(tournament["_id"], state=ROSTER_STATE_CANDIDATE)
    assert [entry["discord_id"] for entry in enrolled] == ["u1"]
    assert [entry["discord_id"] for entry in candidates] == ["u2"]


async def test_import_candidates_is_idempotent_and_keeps_live_entries() -> None:
    registry, tournament = await create_published()
    first = await registry.import_candidates(
        tournament["_id"],
        players=[{"discord_id": "u1", "display_name": "Marcel"}, {"discord_id": "u2"}],
        now=2_100,
    )
    await registry.enroll(tournament["_id"], "u1", now=2_200)
    second = await registry.import_candidates(
        tournament["_id"],
        players=[{"discord_id": "u1"}, {"discord_id": "u2"}, {"discord_id": "u3"}],
        now=2_300,
    )
    assert first == {"imported": 2, "kept": 0}
    assert second == {"imported": 1, "kept": 2}
    roster = await registry.roster(tournament["_id"])
    assert sorted(entry["discord_id"] for entry in roster) == ["u1", "u2", "u3"]
    enrolled = await registry.roster(tournament["_id"], state=ROSTER_STATE_ENROLLED)
    assert [entry["discord_id"] for entry in enrolled] == ["u1"]


async def test_import_candidates_ratchets_the_ratings_and_audits_once() -> None:
    registry, _, audit, _ = build()
    tournament = await registry.create_tournament(tournament_type="pong", name="Cup", locale="fr", now=1_000)
    result = await registry.import_candidates(
        tournament["_id"],
        players=[
            {"discord_id": "u1", "profile": {"current_elo": 1200, "max_elo": 1250}},
            {"discord_id": "u2", "profile": {"current_elo": 1300, "max_elo": 1350}},
        ],
        now=1_100,
    )
    assert result == {"imported": 2, "kept": 0}
    rating = await registry._ratings.get("u1")
    assert (rating["tournament_elo"], rating["tournament_elo_max"]) == (1200, 1250)
    imports = [line for line in audit.lines if line[1].get("action") == "import"]
    assert imports == [
        (
            "tournament.roster",
            {"tournament_id": tournament["_id"], "action": "import", "imported": 2, "kept": 0},
        )
    ]


async def test_import_candidates_reopens_a_departed_entry() -> None:
    registry, tournament = await create_published()
    await add_player(registry, tournament["_id"], "u1", 1200, now=2_100)
    await registry.enroll(tournament["_id"], "u1", now=2_200)
    await registry.depart(tournament["_id"], "u1", now=2_300)
    result = await registry.import_candidates(
        tournament["_id"], players=[{"discord_id": "u1"}], now=2_400
    )
    assert result == {"imported": 1, "kept": 0}
    entry = (await registry.roster(tournament["_id"], state=ROSTER_STATE_CANDIDATE))[0]
    assert entry["_id"] == "tournament:123:pong:1:u1"


async def test_import_candidates_needs_a_live_tournament() -> None:
    registry, tournament = await create_published()
    await registry.transition(tournament["_id"], "open_enrollment", now=2_100)
    await registry.transition(tournament["_id"], "start", now=4_000)
    with pytest.raises(TournamentStateError, match="import lands"):
        await registry.import_candidates(
            tournament["_id"], players=[{"discord_id": "u1"}], now=4_100
        )


async def test_import_candidates_requires_a_discord_id() -> None:
    registry, tournament = await create_published()
    with pytest.raises(ValueError, match="import entry without discord_id"):
        await registry.import_candidates(
            tournament["_id"], players=[{"display_name": "Ghost"}], now=2_100
        )


async def test_refresh_roster_elo_lands_the_bound_profile_id() -> None:
    """A refresh pair carrying the platform-bound aoe2 relic id lands
    it on the seat's profile (2026-12-21): a seat that predates the
    register door's binding resolution keeps its linked account from
    the first refresh on - the intros and the NEXT refresh read the
    relic id from the seat."""
    registry, tournament = await create_published()
    await add_player(registry, tournament["_id"], "u1", 1200, now=2_100)
    result = await registry.refresh_roster_elo(
        tournament["_id"],
        ratings=[{"discord_id": "u1", "profile_id": "1326949", "current_elo": 1400, "max_elo": 1450}],
        now=2_200,
        state=ROSTER_STATE_CANDIDATE,
    )
    assert result == {"updated": 1, "unchanged": 0, "unknown": 0}
    entry = (await registry.roster(tournament["_id"], state=ROSTER_STATE_CANDIDATE))[0]
    assert str((entry.get("profile") or {}).get("profile_id") or "") == "1326949"


async def test_clear_roster_drops_the_enrollment_seats() -> None:
    """The enrollment's clean slate drops every seat (2026-12-21, the
    owner's evening report): the Nettoyer used to keep the imported
    test seats standing from the enrollment states - the tournament
    stays (reusable, never blocked) but the roster clears with the
    rest of the test data, the registrations start over clean."""
    registry, tournament = await create_published()
    tid = tournament["_id"]
    await registry.transition(tid, "open_enrollment", now=2_100)
    await add_player(registry, tid, "u1", 1200, now=2_200)
    await add_player(registry, tid, "u2", 1300, now=2_300)
    cleared = await registry.clear_roster(tid)
    assert cleared == {"cleared": 2}
    assert await registry.roster(tid) == []
    assert await registry.roster(tid, state=ROSTER_STATE_CANDIDATE) == []


async def test_clear_roster_refuses_a_running_tournament() -> None:
    """A running tournament's seats belong to its tables (2026-12-21):
    the clean slate rides the enrollment states alone - the import's
    own states guard the door, anything further down the machine
    refuses."""
    registry, tournament = await create_published()
    tid = tournament["_id"]
    await registry.transition(tid, "open_enrollment", now=2_100)
    await add_player(registry, tid, "u1", 1200, now=2_200)
    await registry.transition(tid, "start", now=3_000)
    with pytest.raises(TournamentStateError):
        await registry.clear_roster(tid)


# --- start: the same-moment freeze ------------------------------------------


async def test_start_refreshes_every_enrolled_profile_at_the_same_moment_and_seeds() -> None:
    refresh = FakeRefresh(updates={"u1": {"current_elo": 1210}})
    audit, events = FakeAudit(), FakeEvents()
    database = MemoryDatabase()
    registry = build_tournament_registry(
        guild_id="123", database=database, audit=audit, events=events, profile_refresh=refresh
    )
    tournament = await registry.create_tournament(tournament_type="pong", name="Cup", locale="fr", now=1_000)
    tid = tournament["_id"]
    await registry.transition(tid, "publish", now=2_000)
    await registry.transition(tid, "open_enrollment", now=3_000)
    await add_player(registry, tid, "u1", 1200, now=3_100)
    await add_player(registry, tid, "u2", 1300, now=3_110)
    await registry.enroll(tid, "u1", now=3_200)
    await registry.enroll(tid, "u2", now=3_210)
    started = await registry.transition(tid, "start", now=4_000)
    assert started["state"] == "running"
    assert refresh.calls == [("u1", 4_000), ("u2", 4_000)]
    roster = await registry.roster(tid, state=ROSTER_STATE_ENROLLED)
    by_id = {entry["discord_id"]: entry for entry in roster}
    assert by_id["u1"]["profile"]["current_elo"] == 1210
    assert by_id["u1"]["seed"] == (2 * 1210 + 1250) // 3
    assert by_id["u2"]["seed"] == (2 * 1300 + 1350) // 3
    assert by_id["u1"]["seeded_at"] == by_id["u2"]["seeded_at"] == 4_000
    assert ("tournament.start", {"tournament_id": tid, "guild_id": "123"}) in events.intents


async def test_start_without_a_refresh_seam_seeds_the_enrollment_profile() -> None:
    registry, tournament = await create_published()
    tid = tournament["_id"]
    await registry.transition(tid, "open_enrollment", now=2_100)
    await add_player(registry, tid, "u1", 1200, now=2_200)
    await registry.enroll(tid, "u1", now=2_300)
    await registry.transition(tid, "start", now=4_000)
    entry = (await registry.roster(tid, state=ROSTER_STATE_ENROLLED))[0]
    assert entry["seed"] == (2 * 1200 + 1250) // 3


# --- hidden ratings (D-PONG-051) --------------------------------------------


async def test_ratings_first_touch_is_the_live_elo() -> None:
    registry, database, _, _ = build()
    rating = await registry._ratings.ratchet("u1", current_elo=1200, max_elo=1250, now=1)
    assert (rating["tournament_elo"], rating["tournament_elo_max"]) == (1200, 1250)
    stored = database.collections["tournament:123:ratings"].docs["u1"]
    assert stored["tournament_elo"] == 1200


async def test_ratings_ratchet_catches_up_and_never_walks_back() -> None:
    registry, _, _, _ = build()
    ratings = registry._ratings
    await ratings.ratchet("u1", current_elo=1200, max_elo=1250, now=1)
    await ratings.record_result("u1", delta=80, now=2)
    walked = await ratings.record_result("u1", delta=-30, now=3)
    assert (walked["tournament_elo"], walked["tournament_elo_max"]) == (1250, 1280)
    caught_up = await ratings.ratchet("u1", current_elo=1600, max_elo=1600, now=4)
    assert (caught_up["tournament_elo"], caught_up["tournament_elo_max"]) == (1600, 1600)
    held = await ratings.ratchet("u1", current_elo=1500, max_elo=1500, now=5)
    assert (held["tournament_elo"], held["tournament_elo_max"]) == (1600, 1600)


async def test_record_result_tracks_the_peak() -> None:
    registry, _, _, _ = build()
    ratings = registry._ratings
    await ratings.ratchet("u1", current_elo=1200, max_elo=1250, now=1)
    peaked = await ratings.record_result("u1", delta=200, now=2)
    assert (peaked["tournament_elo"], peaked["tournament_elo_max"]) == (1400, 1400)


async def test_override_is_audited_and_creates_when_absent() -> None:
    registry, _, audit, _ = build()
    ratings = registry._ratings
    created = await ratings.override("u1", tournament_elo=1500, now=1, actor="admin")
    assert (created["tournament_elo"], created["tournament_elo_max"]) == (1500, 1500)
    adjusted = await ratings.override("u1", tournament_elo=1300, now=2, actor="admin")
    assert (adjusted["tournament_elo"], adjusted["tournament_elo_max"]) == (1300, 1500)
    assert audit.lines == [
        ("tournament.rating.override", {"discord_id": "u1", "tournament_elo": 1500, "actor": "admin"}),
        ("tournament.rating.override", {"discord_id": "u1", "tournament_elo": 1300, "actor": "admin"}),
    ]


def test_tournament_seed_formula() -> None:
    assert tournament_seed({"tournament_elo": 1280, "tournament_elo_max": 1280}) == 1280
    assert tournament_seed({"tournament_elo": 1200, "tournament_elo_max": 1250}) == (2400 + 1250) // 3


async def test_get_rating_on_an_unknown_player_fails_loudly() -> None:
    registry, _, _, _ = build()
    with pytest.raises(ValueError, match="unknown tournament rating"):
        await registry._ratings.get("ghost")


# --- purge ------------------------------------------------------------------


async def test_purge_drops_the_roster_and_the_rounds_keeps_the_tombstone() -> None:
    registry, database, _, _ = build()
    tournament = await registry.create_tournament(tournament_type="pong", name="Cup", locale="fr", now=1_000)
    tid = tournament["_id"]
    await registry.transition(tid, "publish", now=2_000)
    await registry.transition(tid, "open_enrollment", now=2_100)
    await add_player(registry, tid, "u1", 1200, now=2_200)
    rounds = database["tournament:123:rounds"]
    rounds.docs["tournament:123:pong:1:round:1"] = {
        "_id": "tournament:123:pong:1:round:1",
        "tournament_id": tid,
    }
    for action, at in (("start", 3_000), ("close", 4_000), ("finalize", 5_000), ("purge", 6_000)):
        await registry.transition(tid, action, now=at)
    tombstone = await registry.get_tournament(tid)
    assert tombstone is not None and tombstone["state"] == "purged"
    assert database.collections["tournament:123:roster"].docs == {}
    assert rounds.docs == {}
    assert tid in database.collections["tournament:123:tournaments"].docs


async def test_audit_and_events_fire_on_every_transition() -> None:
    registry, _, audit, events = build()
    tournament = await registry.create_tournament(tournament_type="pong", name="Cup", locale="fr", now=1_000)
    await registry.transition(tournament["_id"], "publish", now=2_000)
    actions = [action for action, _ in audit.lines if action == "tournament.transition"]
    assert actions == ["tournament.transition"]
    assert events.intents == [("tournament.publish", {"tournament_id": tournament["_id"], "guild_id": "123"})]
