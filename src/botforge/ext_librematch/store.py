"""libre:match stats store — the provider's OWN history database (#404 T1).

The provider is the source of truth of its perimeter: the RAW match
documents and the per-account status live HERE, in the provider's
namespaced collections — never filtered at ingestion (store first,
exploit later), never read by another service's process.

Collections (all under the ``librematch:`` namespace):

- ``librematch:matches`` — one document per (match, leaderboard): the
  raw upstream payload plus the exploited projection (participants,
  elo deltas, outcome);
- ``librematch:accounts`` — one document per known account: the elo
  status per leaderboard (current + MAX) and the sync freshness;
- ``librematch:bindings`` — the profile -> platform-user mapping pushed
  by the core through ``UpdateSubscriptions`` (the per-USER
  unification's key).
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("botforge.ext_librematch.store")

MATCHES_COLLECTION = "librematch:matches"
ACCOUNTS_COLLECTION = "librematch:accounts"
BINDINGS_COLLECTION = "librematch:bindings"
#: the ELO TIMESERIES (owner 2026-11-25): one document per (profile,
#: board), points ``[at, current, max_so_far]`` sorted ASC - the seat
#: lines read the match's day, and a graph reads the array as-is.
ELO_COLLECTION = "librematch:elo"

DEFAULT_HISTORY_LIMIT = 50


def _int(value: Any) -> int:
    """Coerce to int (0 when None/garbage)."""
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


class LibrematchStore:
    """The provider's own persistence seam over async MongoDB."""

    def __init__(self, database: Any) -> None:
        """Wrap the provider's async Mongo database."""
        self._db = database

    def _matches(self) -> Any:
        """Return the raw match documents collection."""
        return self._db[MATCHES_COLLECTION]

    def _accounts(self) -> Any:
        """Return the per-account status collection."""
        return self._db[ACCOUNTS_COLLECTION]

    def _bindings(self) -> Any:
        """Return the profile -> user mapping collection."""
        return self._db[BINDINGS_COLLECTION]

    async def upsert_matches(self, documents: list[dict[str, Any]]) -> int:
        """Insert or replace the raw match documents; return the new count.

        The document ``_id`` is ``<match_id>:<leaderboard_id>`` — the
        upstream may list the same match id under several leaderboards.
        """
        count = 0
        for doc in documents:
            await self._matches().replace_one({"_id": doc["_id"]}, doc, upsert=True)
            count += 1
        return count

    async def stored_match_ids(self, ids: list[str]) -> set[str]:
        """Return which of the given match ids are already stored."""
        if not ids:
            return set()
        cursor = self._matches().find({"_id": {"$in": list(ids)}}, {"_id": 1})
        return {str(doc["_id"]) async for doc in cursor}

    async def insert_matches_new_only(self, documents: list[dict[str, Any]]) -> int:
        """Insert the matches that do not exist yet; return the inserted count.

        A FINISHED match is immutable — an already stored document is
        never rewritten (the smart-sync rule of #404 T4: the incremental
        sync only ever APPENDS the new games).
        """
        ids = [str(doc["_id"]) for doc in documents]
        stored = await self.stored_match_ids(ids)
        inserted = 0
        for doc in documents:
            if str(doc["_id"]) in stored:
                continue
            try:
                await self._matches().insert_one(doc)
                inserted += 1
            except Exception:
                # a concurrent insert of the same id: the match is
                # already stored — immutability wins, not the error
                logger.debug("match %s already stored concurrently", doc.get("_id"))
        return inserted

    async def count_matches_of_profile(self, profile_id: str) -> int:
        """Count the stored matches of one profile (deep-vs-quick preset)."""
        return int(await self._matches().count_documents({"profile_ids": str(profile_id)}))

    async def find_incomplete_docs(self, profile_id: str, limit: int = 100) -> list[dict[str, Any]]:
        """Return the profile's stored captures of an OLDER era.

        The repair is era-gated (the merlin loops of 2026-11-21: any
        content-based marker midjudged and the deep refetch looped):
        a capture written before the current era \u2014 or by an older
        revision (no era field at all) \u2014 repairs ONCE, the rebuilt
        capture carries the current era and never candidates again,
        whatever the upstream genuinely failed to carry.
        """
        from botforge.ext_librematch.history import CAPTURE_ERA

        marker = {
            "$or": [
                {"capture_era": {"$exists": False}},
                {"capture_era": {"$lt": CAPTURE_ERA}},
            ]
        }
        cursor = self._matches().find({"profile_ids": str(profile_id), **marker})
        return [dict(doc) async for doc in cursor][:limit]

    async def delete_matches(self, doc_ids: list[str]) -> int:
        """Delete stored captures by their document ids (the repair)."""
        removed = 0
        for doc_id in doc_ids:
            if await self._matches().delete_one({"_id": doc_id}) and True:
                removed += 1
        return removed

    async def count_incomplete_matches(self, profile_id: str) -> int:
        """Count the profile's stored matches whose capture is incomplete.

        A document stored by an older revision may carry a raw payload
        WITHOUT the members/description fields (incomplete
        captures) — the heal re-reads the raw, so it cannot invent
        them: those documents need a fresh upstream fetch that REPLACES the
        capture. An empty (or absent) ``players`` list is the marker.
        """
        return len(await self.find_incomplete_docs(profile_id))

    async def find_matches(
        self,
        profile_ids: list[str],
        limit: int = 0,
        since_s: int = 0,
        leaderboard_id: str = "",
        include_invalid: bool = False,
    ) -> list[dict[str, Any]]:
        """Query the stored history: matches of the profiles, newest first.

        An empty ``profile_ids`` means every known account's matches.
        An INVALIDATED match serves too when ``include_invalid`` rides
        (owner 2026-11-24): the listing shows it WITH its status - the
        invalid flag travels on the entry, the PANEL decides. The
        default stays honest: no result, no completion, never played.
        """
        query: dict[str, Any] = {}
        if not include_invalid:
            # a lobby abandoned long ago - no result, no completion -
            # is a game that was never played; the sealer marks it and
            # the serving stays honest (owner 2026-11-23)
            query["invalid"] = {"$ne": True}
        if profile_ids:
            query["profile_ids"] = {"$in": [str(p) for p in profile_ids]}
        if since_s > 0:
            query["finished_at"] = {"$gte": since_s}
        if leaderboard_id:
            query["leaderboard_id"] = str(leaderboard_id)
        # the CONSOLIDATED store serves the index directly (owner
        # 2026-11-25: the state lives here, no per-render gathering):
        # newest end first, the index walks, the cap never scans far
        cursor = self._matches().find(query)
        cursor = cursor.sort("finished_at", -1)
        if limit > 0:
            cursor = cursor.limit(limit)
        return [dict(doc) async for doc in cursor]

    async def board_totals(self) -> dict[str, int]:
        """Read the stored RANKED PLAYERS TOTAL per board (owner 2026-12-01).

        The top% denominator - refreshed by the gated sync pass (one
        light upstream read per board, throttled), the SERVE path
        never waits: what the store knows is the word.
        """
        import time

        cursor = self._db["librematch:boards"].find({}, {"_id": 1, "total": 1, "at": 1})
        out: dict[str, int] = {}
        week = int(time.time()) - 7 * 86400
        async for doc in cursor:
            if int(doc.get("at", 0) or 0) >= week:
                out[str(doc["_id"])] = int(doc.get("total", 0) or 0)
        return out

    async def store_board_total(self, leaderboard_id: str, total: int) -> None:
        """Persist one board's ranked-players total with its stamp."""
        import time

        if not leaderboard_id or int(total) <= 0:
            return
        await self._db["librematch:boards"].replace_one(
            {"_id": str(leaderboard_id)},
            {"_id": str(leaderboard_id), "total": int(total), "at": int(time.time())},
            upsert=True,
        )

    async def stamp_synced(self, profile_ids: list[str], when: int = 0) -> None:
        """Stamp the accounts' LAST history sync (the click's freshness gate).

        The on-demand sync (the listing's click) checks this stamp
        before re-fetching the upstream: a profile synced seconds ago
        answers straight from the store, the STALE ones only wait
        (owner 2026-11-25: "le chargement est beaucoup trop lent").
        """
        ids = [str(p) for p in profile_ids if str(p)]
        if not ids:
            return
        import time

        now = int(when or time.time())
        await self._accounts().update_many({"_id": {"$in": ids}}, {"$set": {"synced_at": now}})

    async def recently_synced(self, profile_ids: list[str], within_s: int) -> set[str]:
        """Return the profile ids whose sync stamp is FRESHER than the window."""
        import time

        ids = [str(p) for p in profile_ids if str(p)]
        if not ids:
            return set()
        floor = int(time.time()) - max(0, int(within_s))
        cursor = self._accounts().find({"_id": {"$in": ids}, "synced_at": {"$gte": floor}}, {"_id": 1})
        return {str(doc["_id"]) async for doc in cursor}

    def _elo(self) -> Any:
        """Return the elo timeseries collection."""
        return self._db[ELO_COLLECTION]

    async def record_elo_points(
        self, profile_id: str, board: str, points: list[tuple[int, int]]
    ) -> None:
        """Append dated elo points to one (profile, board) timeseries.

        Each point carries the RUNNING MAX (owner 2026-11-25: the seat
        lines read the match's day - ``1039 - 1120`` is what the player
        carried THAT day, not today). Cheap and idempotent: duplicates
        fold on upsert, unsorted batches sort before the write.
        """
        profile_id = str(profile_id)
        board = str(board)
        clean = sorted({(int(at), int(cur)) for at, cur in points if int(cur or 0) > 0})
        if not clean:
            return
        doc_id = f"{profile_id}:{board}"
        existing = await self._elo().find_one({"_id": doc_id}) or {}
        series: list[list[int]] = [list(p) for p in (existing.get("points") or [])]
        known = {(p[0], p[1]) for p in series}
        peak = max((p[2] for p in series), default=0)
        for at, cur in clean:
            if (at, cur) in known:
                continue
            peak = max(peak, cur)
            series.append([at, cur, peak])
        series.sort(key=lambda p: p[0])
        await self._elo().update_one(
            {"_id": doc_id},
            {"$set": {"profile_id": profile_id, "board": board, "points": series}},
            upsert=True,
        )

    async def elo_as_of(
        self, profile_ids: list[str], at_s: int, boards: tuple[str, ...] = ("3", "4")
    ) -> dict[str, dict[str, tuple[int, int]]]:
        """Read the elo (current, running-max) AS OF one moment.

        The LAST point at or before ``at_s`` answers (owner
        2026-11-25): before the first point the profile carries
        nothing - the caller renders the absent line, never a guess.
        """
        ids = [str(p) for p in profile_ids if str(p)]
        out: dict[str, dict[str, tuple[int, int]]] = {}
        if not ids or at_s <= 0:
            return out
        cursor = self._elo().find({"profile_id": {"$in": ids}, "board": {"$in": list(boards)}})
        async for doc in cursor:
            series = sorted(
                p for p in doc.get("points") or [] if isinstance(p, (list, tuple)) and len(p) >= 2
            )
            row = [p for p in series if int(p[0]) <= at_s]
            if not row:
                continue
            cur = int(row[-1][1])
            peak = int(row[-1][2]) if len(row[-1]) >= 3 else cur
            out.setdefault(str(doc.get("profile_id")), {})[str(doc.get("board"))] = (cur, peak)
        return out

    async def ensure_indexes(self) -> None:
        """Create the provider's hot-path indexes (idempotent, best-effort).

        Rule 5 (one owner per collection): the provider ensures ITS
        OWN collections' indexes at ITS boot. The listing's read
        (`profile_ids $in` + `finished_at` sort) was a COLLSCAN over
        the whole raw history (owner 2026-11-25: "le chargement est
        beaucoup trop lent - probl\u00e8me d'index") \u2014 the compound
        index walks it in one seek.
        """
        try:
            # the matches: the ids and the dates, one index per READ
            await self._matches().create_index([("profile_ids", 1), ("finished_at", -1)])
            # the LISTING's true shape (owner 2026-11-26: "indexes mongo
            # pour optimiser le traitement beaucoup trop lent"): the
            # profile scan filters the invalid seals and sorts by date
            await self._matches().create_index(
                [("profile_ids", 1), ("invalid", 1), ("finished_at", -1)]
            )
            await self._matches().create_index([("match_id", 1)])
            await self._matches().create_index([("finished_at", -1)])
            await self._matches().create_index([("started_at", -1)])
            await self._matches().create_index([("leaderboard_id", 1), ("finished_at", -1)])
            # the direct ENTITY access (owner 2026-11-25): a civ or a
            # map reads every match it ever rode - multikey array
            await self._matches().create_index("map_name")
            await self._matches().create_index("players.civ")
            # the bindings: the user's profiles resolve directly, the
            # profile's owner (the find_binding_by_profile read) too
            await self._bindings().create_index([("user_id", 1)])
            await self._bindings().create_index([("game_key", 1), ("profile_id", 1)])
            logger.info("libre:match indexes ensured")
        except Exception:
            logger.warning("libre:match index creation failed \u2014 best-effort", exc_info=True)

    async def invalidate_stale_matches(self, stale_after_s: int = 86400) -> int:
        """Flag the never-played captures: started long ago, never decided.

        A match older than ``stale_after_s`` that never saw a VALID
        DECISION is a capture of a lobby that never ran (owner
        2026-11-23: a result never heard from again for more than a
        day means the game was never played). A valid decision is a
        finished timestamp WITH a winner AND at least two players -
        the abandoned captures often carry a completion or a lone
        self-reported outcome, so the OLD narrow $or (no completion,
        no winner) matched nothing on the live store (merlin log,
        nModified 0). Marked ``invalid`` once - the serving and the
        panels skip it, the raw document stays for the archaeology.
        """
        import time as _time

        deadline = int(_time.time()) - int(stale_after_s)
        decided = {"finished_at": {"$gt": 0}, "winners.0": {"$exists": True}}
        query = {
            "invalid": {"$ne": True},
            "started_at": {"$lt": deadline},
            "$or": [
                {"$nor": [decided]},  # never finished, or no winner
                {"profile_ids.1": {"$exists": False}},  # a solo "lobby"
            ],
        }
        result = await self._matches().update_many(query, {"$set": {"invalid": True}})
        return int(getattr(result, "modified_count", 0) or 0)

    async def find_undecoded_matches(
        self, profile_ids: list[str], limit: int = 25
    ) -> list[dict[str, Any]]:
        """List the stored matches whose encoded fields are not decoded yet.

        The decode step (T2) exploits the stored documents AFTER the
        ingestion — this is its work queue, newest first.
        """
        query: dict[str, Any] = {"options_json": ""}
        if profile_ids:
            query["profile_ids"] = {"$in": [str(p) for p in profile_ids]}
        cursor = self._matches().find(query)
        cursor = cursor.sort("finished_at", -1)
        return [dict(doc) async for doc in cursor.limit(limit)]

    async def update_match_fields(self, doc_id: str, fields: dict[str, Any]) -> None:
        """Patch the projection fields of one stored match document."""
        await self._matches().update_one({"_id": doc_id}, {"$set": fields})

    async def count_matches_since(self, profile_ids: list[str], since_s: int) -> int:
        """Count the matches of the profiles finished after ``since_s``."""
        query: dict[str, Any] = {"finished_at": {"$gte": since_s}}
        if profile_ids:
            query["profile_ids"] = {"$in": [str(p) for p in profile_ids]}
        return int(await self._matches().count_documents(query))

    async def upsert_account(self, document: dict[str, Any]) -> None:
        """Insert or replace one account's status document."""
        await self._accounts().replace_one({"_id": document["_id"]}, document, upsert=True)

    async def upsert_seen_accounts(
        self, updates: dict[str, dict[str, dict[str, int]]]
    ) -> None:
        """Merge the ENCOUNTERED seats' boards into the accounts."""
        if not updates:
            return
        accounts = self._db["librematch:accounts"]
        for profile_id, fresh in updates.items():
            existing = await accounts.find_one({"_id": profile_id}) or {}
            boards = dict(existing.get("leaderboards") or {})
            for board, entry in fresh.items():
                old = boards.get(board) or {}
                # An AUTHORITY-written entry (rank/wins/losses set by
                # the stats, or the honest ``none`` probe) is never
                # downgraded by the encounter harvest \u2014 the seen
                # fold only fills the gaps (owner 2026-11-22).
                if old and (
                    _int(old.get("rank"))
                    or _int(old.get("wins"))
                    or _int(old.get("losses"))
                    or bool(old.get("none"))
                ):
                    continue
                boards[board] = {
                    "current": entry.get("current", 0),
                    "max": max(_int(old.get("max")), _int(entry.get("max"))),
                    "rank": _int(entry.get("rank", 0)),
                    "wins": _int(entry.get("wins", 0)),
                    "losses": _int(entry.get("losses", 0)),
                }
            await accounts.replace_one(
                {"_id": profile_id},
                {**existing, "_id": profile_id, "leaderboards": boards},
                upsert=True,
            )

    async def mark_missing_board(self, profile_id: str, board_id: str) -> None:
        """Mark one honestly-absent board (the probe never repeats)."""
        accounts = self._db["librematch:accounts"]
        profile_id, board_id = str(profile_id), str(board_id)
        existing = await accounts.find_one({"_id": profile_id}) or {}
        boards = dict(existing.get("leaderboards") or {})
        old = boards.get(board_id) or {}
        if int(old.get("current") or 0) or int(old.get("max") or 0):
            return
        boards[board_id] = {**old, "current": 0, "max": 0, "none": True}
        await accounts.replace_one(
            {"_id": profile_id},
            {**existing, "_id": profile_id, "leaderboards": boards},
            upsert=True,
        )

    async def find_accounts(self, profile_ids: list[str]) -> list[dict[str, Any]]:
        """Return the status documents of the accounts (missing ones absent)."""
        if not profile_ids:
            return []
        cursor = self._accounts().find({"_id": {"$in": [str(p) for p in profile_ids]}})
        return [dict(doc) async for doc in cursor]

    async def list_known_profiles(self) -> list[str]:
        """List every account the store has a status or binding for."""
        cursor = self._accounts().find({}, {"_id": 1})
        profiles = {str(doc["_id"]) async for doc in cursor}
        cursor = self._bindings().find({}, {"_id": 1})
        profiles |= {str(doc["_id"]) async for doc in cursor}
        return sorted(profiles)

    async def list_bound_profiles(self) -> list[str]:
        """List only the BOUND accounts \u2014 the bot's own users.

        The periodic sync loops must never walk the MET players: the
        encounter fold already harvests their boards (no extra call,
        owner 2026-11-22), and a known-player sweep would deep-fetch
        the history of every opponent ever met \u2014 each fetch folding
        HIS opponents in, an exponential cascade (merlin 2026-11-22:
        the post-purge boot walked thousands of unrelated profiles).
        """
        cursor = self._bindings().find({}, {"_id": 1})
        return sorted({str(doc["_id"]) async for doc in cursor})

    async def upsert_bindings(self, profile_ids: list[str], user_ids: list[str]) -> int:
        """Record the profile -> user mapping pushed by the core.

        ``user_ids`` is parallel to ``profile_ids``; an empty owner
        entry keeps whatever mapping is already stored (the core may
        push a list without owners — the realtime reconciliation).
        """
        count = 0
        for profile_id, user_id in zip(
            [str(p) for p in profile_ids],
            [str(u) for u in user_ids],
            strict=False,
        ):
            if not user_id:
                count += 1
                continue
            await self._bindings().replace_one(
                {"_id": profile_id},
                {"_id": profile_id, "user_id": user_id},
                upsert=True,
            )
            count += 1
        return count

    async def find_profiles_of_user(self, user_id: str) -> list[str]:
        """Return the platform user's known accounts (the unification's key)."""
        cursor = self._bindings().find({"user_id": str(user_id)}, {"_id": 1})
        profiles = [str(doc["_id"]) async for doc in cursor]
        return sorted(profiles)

    async def find_user_of_profile(self, profile_id: str) -> str:
        """Return the account's platform owner; empty when unknown."""
        doc = await self._bindings().find_one({"_id": str(profile_id)})
        return str(doc.get("user_id", "")) if doc is not None else ""
