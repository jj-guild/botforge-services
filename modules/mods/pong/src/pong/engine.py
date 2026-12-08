
"""The pong season engine v0: the tournament machinery over the registry.

The platform's season panels own the player-facing lifecycle (P3);
this engine owns the tournament machinery through the merged registry
(part A): every state move rides the registry's one-way machine
(D-PONG-038) and the roster stays the single truth (D-PONG-052
candidates in, deliberate validation out). The round documents ride the
mod's own storage seam (ModStorage's namespaced collection, R8: a mod
never touches a Mongo collection raw); the registry's own rounds API
replaces it when part D lands.

R6: no Discord, no network - the cog renders, the engine decides.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from botforge.core.services.mod_layout import default_repo_root
from botforge.core.services.mod_storage import ModStorage
from botforge.core.services.tournament_registry import (
    ROSTER_STATE_CANDIDATE,
    ROSTER_STATE_ENROLLED,
    TournamentStateError,
    build_tournament_registry,
)
from botforge.mods.pong.pairing import neutral_table_names, pair_seed_adjacent


def _table_player(entry: dict[str, Any]) -> dict[str, Any]:
    """Project one roster entry onto the round document's player shape."""
    profile = dict(entry.get("profile") or {})
    return {
        "discord_id": str(entry.get("discord_id") or ""),
        "display_name": str(entry.get("display_name") or ""),
        "profile_id": str(profile.get("profile_id") or ""),
        "seed": int(entry.get("seed") or 0),
    }


def _declared_settings() -> dict[str, Any]:
    """The mod's declared settings (mod.yaml): the engine's data."""
    repo_root = default_repo_root() or Path.cwd()
    conf = repo_root / "modules" / "mods" / "pong" / "conf" / "mod.yaml"
    data = yaml.safe_load(conf.read_text(encoding="utf-8")) or {}
    return dict(data.get("settings") or {})


class PongSeasonEngine:
    """One guild's pong engine: the registry machine plus the rounds."""

    TOURNAMENT_TYPE = "pong"

    def __init__(self, *, guild_id: str, database: Any) -> None:
        """Wire the registry and the rounds collection over the database."""
        self._guild_id = str(guild_id)
        self._database = database
        self._registry = build_tournament_registry(guild_id=self._guild_id, database=database)

    async def live_tournament(self) -> dict[str, Any] | None:
        """Return the guild's live pong tournament (None when absent)."""
        for document in await self._registry.live_tournaments():
            if str(document.get("type") or "") == self.TOURNAMENT_TYPE:
                return document
        return None

    async def ensure_tournament(self, *, name: str, locale: str, now: int) -> dict[str, Any]:
        """Return the live tournament, creating and opening it when absent."""
        live = await self.live_tournament()
        if live is not None:
            return live
        document = await self._registry.create_tournament(
            tournament_type=self.TOURNAMENT_TYPE, name=name, locale=locale, now=now
        )
        published = await self._registry.transition(str(document["_id"]), "publish", now)
        return await self._registry.transition(str(published["_id"]), "open_enrollment", now)

    async def import_roster(
        self, tournament_id: str, *, players: list[dict[str, Any]], now: int
    ) -> dict[str, int]:
        """Bulk-import the roster as candidates (D-PONG-052)."""
        return await self._registry.import_candidates(tournament_id, players=players, now=now)

    async def validate_candidates(self, tournament_id: str, *, now: int) -> dict[str, int]:
        """Enroll every candidate: the admin's deliberate validation."""
        candidates = await self._registry.roster(tournament_id, state=ROSTER_STATE_CANDIDATE)
        for entry in candidates:
            await self._registry.enroll(tournament_id, str(entry["discord_id"]), now)
        participants = await self._registry.roster(tournament_id, state=ROSTER_STATE_ENROLLED)
        return {"enrolled": len(candidates), "participants": len(participants)}

    async def start(self, tournament_id: str, *, now: int) -> dict[str, Any]:
        """Start the tournament: the registry freezes and seeds the roster."""
        document = await self._registry.transition(tournament_id, "start", now)
        roster = await self._registry.roster(tournament_id, state=ROSTER_STATE_ENROLLED)
        return {"tournament": document, "roster": roster}

    async def open_round(self, tournament_id: str, *, now: int) -> dict[str, Any]:
        """Open the next round: seed-adjacent pairs, neutral tables, presets."""
        document = await self._registry.get_tournament(tournament_id)
        if document is None:
            raise ValueError(f"unknown tournament {tournament_id!r}")
        state = str(document.get("state") or "")
        if state != "running":
            raise TournamentStateError(
                f"tournament {tournament_id!r} is {state!r} - start it before opening a round"
            )
        roster = await self._registry.roster(tournament_id, state=ROSTER_STATE_ENROLLED)
        if not roster:
            raise ValueError(f"tournament {tournament_id!r} has no enrolled player")
        settings = _declared_settings()
        rounds = await self._load_rounds(tournament_id)
        round_index = max((int(item.get("round") or 0) for item in rounds), default=0) + 1
        pairs, waitlist = pair_seed_adjacent(roster)
        names = neutral_table_names(len(pairs), tournament_id=tournament_id, round_index=round_index)
        round_document = {
            "_id": f"{tournament_id}:round:{round_index}",
            "tournament_id": tournament_id,
            "tournament_name": str(document.get("name") or ""),
            "round": round_index,
            "bo_format": int(settings.get("bo_format") or 5),
            "round_window": str(settings.get("round_window") or "wed_tue"),
            "civs_remaining": int(settings.get("civs_remaining") or 0),
            "map_pool_preset": str(settings.get("draft_map_preset") or ""),
            "civ_draft_base_preset": settings.get("civ_draft_base_preset"),
            "tables": [
                {
                    "index": index,
                    "name": names[index],
                    "channel_id": "",
                    "players": [_table_player(entry) for entry in pair],
                }
                for index, pair in enumerate(pairs)
            ],
            "waitlist": [_table_player(entry) for entry in waitlist],
            "created_at": now,
        }
        await self._save_round(round_document)
        return round_document

    async def record_channels(self, round_id: str, mapping: dict[str, str]) -> dict[str, Any] | None:
        """Persist the provisioned table channel ids onto the round document."""
        document = await self._load_round(round_id)
        if document is None:
            return None
        for table in document.get("tables") or ():
            channel_id = str(mapping.get(str(table.get("name") or "")) or "")
            if channel_id:
                table["channel_id"] = channel_id
        await self._save_round(document)
        return document

    def _rounds(self) -> Any:
        """The round documents' collection (the mod's storage seam, R8)."""
        return ModStorage(self._database, "pong").collection("rounds")

    async def _save_round(self, document: dict[str, Any]) -> None:
        """Upsert one round document (the round id is the stable id)."""
        await self._rounds().replace_one({"_id": document["_id"]}, document, upsert=True)

    async def _load_round(self, round_id: str) -> dict[str, Any] | None:
        """Return one round document (None when absent)."""
        document = await self._rounds().find_one({"_id": round_id})
        return dict(document) if document is not None else None

    async def _load_rounds(self, tournament_id: str) -> list[dict[str, Any]]:
        """Every stored round of one tournament."""
        cursor = self._rounds().find({"tournament_id": tournament_id})
        return [dict(item) async for item in cursor]
