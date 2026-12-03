"""Kingdom mod territories & maps service (botforge-services#163, T3).

Reference §6-§10 + decision D31: the admin-managed map catalog, the
random season draw without duplicates, the per-season "map is out"
state, the admin ejection with an automatic replacement, and the
idempotent ownership-transfer primitive reused by T4/T5/T7.

The cadastre **effects** of a map (CADASTRE.md) are stored as data on
the catalog entry and applied by the later slices — this service owns
possession and drawing only (issue #163 scope note).
"""
from __future__ import annotations

import logging
import random
from typing import TYPE_CHECKING, ClassVar

from botforge.mods.kingdom.service import (
    KingdomModError,
    KingdomNotFoundError,
    NoSeasonError,
)

from .game_clock import game_now
from .models import TerritoryModel

if TYPE_CHECKING:
    from botforge.mods.kingdom.service import KingdomService
    from botforge.mods.kingdom.storage import KingdomStore

    from .config import KingdomSeasonConfig
    from .models import SeasonState

logger = logging.getLogger("kingdoms.territories")


class MapPoolExhaustedError(KingdomModError):
    """Raised when the allowed-map catalog cannot cover a draw (§7, D31).

    ``missing`` context entry tells the admin how many more maps the
    catalog needs; the caller surfaces it as an admin warning.
    """

    code = "KINGDOMS_MAP_POOL_EXHAUSTED"
    message_key = "kingdoms.errors.map_pool_exhausted"

    def __init__(self, message: str, *, missing: int = 0) -> None:
        """Create the error with the missing-map count for the admin."""
        super().__init__(message, missing=str(missing))
        self.missing = missing


class TerritoryNotFoundError(KingdomModError):
    """Raised when no territory of the current data set matches."""

    code = "KINGDOMS_TERRITORY_NOT_FOUND"
    message_key = "kingdoms.errors.territory_not_found"


class TerritoryService:
    """Territory possession and map-drawing rules (reference §6-§10)."""

    def __init__(
        self,
        store: KingdomStore,
        config: KingdomSeasonConfig,
        kingdoms_service: KingdomService,
    ) -> None:
        """Store the seams: persistence, season config, and the enrollment service."""
        self._store = store
        self._config = config
        self._kingdoms = kingdoms_service
        self._map_migration_done = False

    # cadastre-diplomatie-v1 (Drasah 15/10): the official map list
    # ERASES the v0 catalog; the v0-only maps (Altai, Babel,
    # Hideout, Highland, Siberia) no longer exist. A territory drawn
    # before the patch and still referencing one is REMAPPED here to a
    # close cousin of the new catalog — best effort, once per process.
    _REMOVED_MAP_FALLBACKS: ClassVar[dict[str, tuple[str, ...]]] = {
        "altai": ("conquete-de-la-montagne", "crete-montagneuse"),
        "babel": ("huis-clos", "megarandom"),
        "hideout": ("crete-montagneuse", "chaine-de-montagne"),
        "highland": ("montagnes", "kilimandjaro"),
        "siberia": ("scandinavie", "nomade-marin"),
    }

    async def migrate_removed_map_keys(self) -> int:
        """Remap the territories of removed v0 maps onto the new catalog.

        Returns the migrated count. The replacement map follows the
        ``_REMOVED_MAP_FALLBACKS`` cousin, or any undrawn catalog map —
        a territory is NEVER left pointing at a map that no longer
        exists. Runs once per process (the flag), at the first
        territory read, so every entry point (boot, restore, attack)
        converges.
        """
        if self._map_migration_done:
            return 0
        self._map_migration_done = True
        catalog = [entry.key for entry in self._config.maps]
        catalog_set = set(catalog)
        if not catalog_set:
            return 0
        migrated = 0
        for territory in await self.territories():
            if territory.map_key in catalog_set:
                continue
            already = await self.drawn_map_keys()
            already.discard(territory.map_key)
            candidates = [
                key
                for key in self._REMOVED_MAP_FALLBACKS.get(territory.map_key, ())
                if key in catalog_set and key not in already
            ]
            if not candidates:
                candidates = [key for key in catalog if key not in already]
            if not candidates:
                continue
            territory.map_key = candidates[0]
            await self._store.upsert_territory(territory.to_mongo())
            migrated += 1
            logger.info(
                "kingdom: territory %s remapped onto %s (cadastre v1 migration)",
                territory.id,
                territory.map_key,
            )
        return migrated

    async def territories(self) -> list[TerritoryModel]:
        """Return every territory of the current data set."""
        if not self._map_migration_done:
            await self.migrate_removed_map_keys()
        return [TerritoryModel.from_mongo(doc) for doc in await self._store.find_territories()]

    async def drawn_map_keys(self) -> set[str]:
        """Return the "out" map keys: drawn once, never redrawn this season (§8).

        Drawn territories plus the ejected maps recorded on the season
        document — an ejected map stays out for the whole season.
        """
        keys = {territory.map_key for territory in await self.territories()}
        season = await self._kingdoms.current_season()
        return keys | set(season.out_maps) if season is not None else keys

    async def wipe_territories(self) -> int:
        """Clear every drawn territory (faux-depart-coherence-v1, Drasah 03/12).

        The false start returns the season to its ORIGIN : the aborted
        departure's draw must NOT survive — the next departure re-draws
        its initial slice against whatever kingdoms re-enroll (the
        skip-guard « territories exist » would otherwise freeze a
        stale peopling). Returns the wiped count, never raises on an
        already-empty world.
        """
        territories = await self.territories()
        for territory in territories:
            await self._store.delete_territory(territory.id)
        if territories:
            logger.info(
                "kingdom: %d drawn territories wiped (false start)",
                len(territories),
            )
        return len(territories)

    async def draw_initial(self, *, seed: int | None = None) -> list[TerritoryModel]:
        """Draw the season's initial territories (§6.3).

        N per player kingdom + M for Gaïa, random, without duplicates.

        Fails atomically with an admin-actionable error when the catalog
        is too small (§7) — nothing is persisted then. ``seed`` exists for
        deterministic tests only.

        faux-depart-coherence-v2 (Drasah 03/12) : the draw is a TOP-UP,
        not an all-or-nothing slice. A stray territory (Gaïa's Lord's
        Day residue from an aborted run, a mid-draw crash) must never
        freeze the whole peopling through the old « territories exist »
        skip — each kingdom missing its slice gets exactly the missing
        count; complete kingdoms are never touched (idempotent, a
        second call never duplicates).
        """
        season = await self._require_season()
        kingdoms = await self._kingdoms.kingdoms()
        player_kingdoms = [kingdom for kingdom in kingdoms if not kingdom.is_gaia]
        gaia = next((kingdom for kingdom in kingdoms if kingdom.is_gaia), None)
        existing = await self.territories()
        owned: dict[Any, int] = {}
        for territory in existing:
            owned[territory.owner_kingdom_id] = owned.get(territory.owner_kingdom_id, 0) + 1
        needs: list[tuple[Any, int]] = [
            (kingdom, self._config.territories_per_kingdom - owned.get(kingdom.id, 0))
            for kingdom in player_kingdoms
        ]
        if gaia is not None:
            needs.append((gaia, self._config.gaia_territories - owned.get(gaia.id, 0)))
        needs = [(kingdom, missing) for kingdom, missing in needs if missing > 0]
        if not needs:
            return existing
        wanted = sum(missing for _, missing in needs)
        catalog = [entry.key for entry in self._config.maps]
        already = await self.drawn_map_keys()
        pool = [key for key in catalog if key not in already]
        if len(pool) < wanted:
            raise MapPoolExhaustedError(
                "the allowed-map catalog cannot cover the initial draw",
                missing=wanted - len(pool),
            )
        rng = random.Random(seed)  # noqa: S311 - game draw, not crypto
        rng.shuffle(pool)
        cursor = 0
        created: list[TerritoryModel] = []
        for kingdom, missing in needs:
            for _ in range(missing):
                created.append(self._new_territory(season, pool[cursor], kingdom.id))
                cursor += 1
        for territory in created:
            await self._store.upsert_territory(territory.to_mongo())
        logger.info(
            "kingdom: initial draw — %s missing territories over %s kingdom(s)",
            cursor,
            len(needs),
        )
        return created

    async def draw_map_for(self, owner_kingdom_id: str, map_key: str) -> TerritoryModel:
        """Draw one specific allowed map as a territory (T5/T7 helper).

        Refuses out maps (§8) and maps outside the admin catalog; used
        by the Lord's Day Gaia draw, the exploration reward and the
        Explorateur technology.
        """
        season = await self._require_season()
        catalog = {entry.key for entry in self._config.maps}
        if map_key not in catalog:
            raise TerritoryNotFoundError("this map is not in the allowed catalog")
        if map_key in await self.drawn_map_keys():
            raise MapPoolExhaustedError("this map is already out for the season", missing=0)
        territory = self._new_territory(season, map_key, owner_kingdom_id)
        await self._store.upsert_territory(territory.to_mongo())
        logger.info("kingdom: map %s drawn for %s", map_key, owner_kingdom_id)
        return territory

    async def draw_initial_for(
        self,
        owner_kingdom_id: str,
        *,
        seed: int | None = None,
    ) -> list[TerritoryModel]:
        """Draw the initial territories for ONE kingdom (§6.3, approval flow).

        Same pool rules as :meth:`draw_initial` — the per-kingdom count
        (``territories_per_kingdom``, or ``gaia_territories`` for Gaïa),
        random, without duplicates, atomic on catalog exhaustion.

        Idempotent guard: when the kingdom already owns territories, the
        call is a no-op returning them — approving twice never duplicates.
        """
        season = await self._require_season()
        kingdoms = await self._kingdoms.kingdoms()
        kingdom = next((item for item in kingdoms if item.id == owner_kingdom_id), None)
        if kingdom is None:
            raise KingdomNotFoundError("no kingdom with this id in the current season")
        existing = [
            territory
            for territory in await self.territories()
            if territory.owner_kingdom_id == owner_kingdom_id
        ]
        if existing:
            return existing
        wanted = self._config.gaia_territories if kingdom.is_gaia else self._config.territories_per_kingdom
        catalog = [entry.key for entry in self._config.maps]
        already = await self.drawn_map_keys()
        pool = [key for key in catalog if key not in already]
        if len(pool) < wanted:
            raise MapPoolExhaustedError(
                "the allowed-map catalog cannot cover this kingdom's draw",
                missing=wanted - len(pool),
            )
        rng = random.Random(seed)  # noqa: S311 - game draw, not crypto
        rng.shuffle(pool)
        created = [
            self._new_territory(season, pool[cursor], owner_kingdom_id)
            for cursor in range(wanted)
        ]
        for territory in created:
            await self._store.upsert_territory(territory.to_mongo())
        logger.info("kingdom: initial draw for %s — %s territories", owner_kingdom_id, wanted)
        return created

    async def transfer(self, territory_id: str, new_owner_kingdom_id: str) -> TerritoryModel:
        """Idempotent ownership transfer (§9, primitive for T4/T5/T7).

        Transferring to the current owner is a no-op; the target kingdom
        must exist (Gaïa included — conquered by, corruption…).
        """
        await self._require_season()
        territory = await self._find_territory(territory_id)
        kingdoms = await self._kingdoms.kingdoms()
        if not any(kingdom.id == new_owner_kingdom_id for kingdom in kingdoms):
            raise KingdomNotFoundError("no kingdom with this id in the current season")
        if territory.owner_kingdom_id == new_owner_kingdom_id:
            return territory
        territory.owner_kingdom_id = new_owner_kingdom_id
        await self._store.upsert_territory(territory.to_mongo())
        logger.info(
            "kingdom: territory %s (%s) transferred to %s",
            territory.id,
            territory.map_key,
            new_owner_kingdom_id,
        )
        return territory

    async def eject(self, map_key: str, *, seed: int | None = None) -> TerritoryModel:
        """Admin ejection (§9): remove the drawn map, replace it.

        The replacement goes to the same owner with a random non-out map.

        Fails atomically when no replacement exists — the drawn map then
        stays in place and the admin is warned (issue #163 spec 4).
        """
        await self._require_season()
        territories = await self.territories()
        territory = next((item for item in territories if item.map_key == map_key), None)
        if territory is None:
            raise TerritoryNotFoundError("this map is not a drawn territory of the current season")
        catalog = [entry.key for entry in self._config.maps]
        already = {item.map_key for item in territories}
        pool = [key for key in catalog if key not in already]
        if not pool:
            raise MapPoolExhaustedError("no non-out map remains as a replacement", missing=1)
        rng = random.Random(seed)  # noqa: S311 - game draw, not crypto
        replacement_key = rng.choice(pool)
        season = await self._require_season()
        if map_key not in season.out_maps:
            season.out_maps = [*season.out_maps, map_key]
        await self._store.upsert_season(season.to_mongo())
        replacement = TerritoryModel(
            _id=territory.id,
            season_id=territory.season_id,
            map_key=replacement_key,
            owner_kingdom_id=territory.owner_kingdom_id,
            drawn_at=game_now(),
        )
        await self._store.upsert_territory(replacement.to_mongo())
        logger.info(
            "kingdom: map %s ejected, replaced by %s for %s",
            map_key,
            replacement_key,
            territory.owner_kingdom_id,
        )
        return replacement

    # -----------------------------------------------------------------
    # The Distributeur's admin levers (the reference's injector, 20/11)
    # -----------------------------------------------------------------

    async def shield_territory(self, map_key: str, hours: float) -> TerritoryModel:
        """Shield a drawn territory for ``hours`` (admin lever, no cost).

        The reference's « 🛡 Bouclier 48h »: the Garde Royale shield is
        forced without buying anything — ``protected_until`` moves to
        the game now plus the window.
        """
        from datetime import timedelta

        territory = await self._find_by_map_key(map_key)
        territory.protected_until = game_now() + timedelta(hours=float(hours))
        await self._store.upsert_territory(territory.to_mongo())
        logger.info(
            "kingdom: map %s shielded for %sh (distributor)", map_key, hours
        )
        return territory

    async def unshield_territory(self, map_key: str) -> TerritoryModel:
        """Clear a territory's shield (admin lever)."""
        territory = await self._find_by_map_key(map_key)
        territory.protected_until = None
        await self._store.upsert_territory(territory.to_mongo())
        logger.info("kingdom: map %s shield cleared (distributor)", map_key)
        return territory

    async def retire_territory(self, map_key: str) -> TerritoryModel:
        """Retire a territory: the map goes out, no replacement drawn.

        The reference's « - Retirer » (hors saison): the kingdom loses
        the territory AND the map leaves the season's pool — unlike the
        ejection, NOTHING replaces it.
        """
        await self._require_season()
        territory = await self._find_by_map_key(map_key)
        season = await self._require_season()
        if map_key not in season.out_maps:
            season.out_maps = [*season.out_maps, map_key]
            await self._store.upsert_season(season.to_mongo())
        await self._store.delete_territory(territory.id)
        logger.info("kingdom: map %s retired, out for the season (distributor)", map_key)
        return territory

    async def _find_by_map_key(self, map_key: str) -> TerritoryModel:
        """Return the drawn territory of a map key, or raise."""
        territory = next(
            (item for item in await self.territories() if item.map_key == map_key),
            None,
        )
        if territory is None:
            raise TerritoryNotFoundError("this map is not a drawn territory of the current season")
        return territory

    async def territory_count_by_kingdom(self) -> dict[str, int]:
        """Return owned-territory counts per kingdom id (Conquest basis, T8)."""
        counts: dict[str, int] = {}
        for territory in await self.territories():
            counts[territory.owner_kingdom_id] = counts.get(territory.owner_kingdom_id, 0) + 1
        return counts

    async def _require_season(self) -> SeasonState:
        """Return the running season or raise the no-season error."""
        season = await self._kingdoms.current_season()
        if season is None:
            raise NoSeasonError("no season is running")
        return season

    async def _find_territory(self, territory_id: str) -> TerritoryModel:
        """Return the territory document or raise a not-found error."""
        territory = next(
            (item for item in await self.territories() if item.id == territory_id),
            None,
        )
        if territory is None:
            raise TerritoryNotFoundError("no territory with this id in the current data set")
        return territory

    @staticmethod
    def _new_territory(season: SeasonState, map_key: str, owner_kingdom_id: str) -> TerritoryModel:
        """Build one territory document with a season-unique id."""
        return TerritoryModel(
            _id=f"{season.id}-t-{map_key}",
            season_id=season.id,
            map_key=map_key,
            owner_kingdom_id=owner_kingdom_id,
            drawn_at=game_now(),
        )
