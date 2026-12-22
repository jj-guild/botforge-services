"""Kingdom Chef Mercenaire service (chef-mercenaire-v2, Drasah 22/12).

The Chef Mercenaire is a PEDDLER, not an auctioneer — the auction is
RETIRED (Drasah 22/12): he carries FIVE civilization contracts at
random prices, his table is drawn anew at EVERY appearance, and he
NEVER announces himself.

Rules frozen by Drasah (22/12):
- BETA seasons: the stand is open AT ALL TIMES, the table redraws
  every REAL Paris day (the beta rule — testing at any hour);
- CLASSIC seasons: the Chief POPS one random day of the week, his
  arrival anywhere between 20h00 and 03h00 REAL Paris, he stays 1-2
  hours, and NO ONE is told — the only way to find him is to look at
  the taverne from time to time;
- the table: 5 civs drawn from the catalogue minus the civs under
  ACTIVE contracts (married civs ARE offerable — a marriage never
  locked anything), each at a random price 2-4 écus with no logic,
  carrying 1-2 draft uses — the 3-uses contract is the ULTRA RARE
  jackpot;
- a contract is bought FIRM by the signing lord's personal purse and
  belongs to his KINGDOM: a civ under contract is exclusive to that
  kingdom while its uses live; when they run out the contract ENDS
  and the civ returns to the Chief's pool.

The market state rides the season document (`SeasonState.mercenary_market`,
`SeasonState.mercenary_pop`) and the contracts ride the kingdom
(`KingdomModel.mercenary_contracts`) — plain data, restart-safe.
"""
from __future__ import annotations

import logging
import random
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from botforge.mods.kingdom.attacks import NotEnrolledError
from botforge.mods.kingdom.service import KingdomModError, NoSeasonError

if TYPE_CHECKING:
    from botforge.mods.kingdom.config import KingdomSeasonConfig, MercenarySettings
    from botforge.mods.kingdom.models import KingdomModel, LordModel
    from botforge.mods.kingdom.storage import KingdomStore

logger = logging.getLogger("kingdom.mercenary")

DEFAULT_TZ = "Europe/Paris"
"""The Chief's wall clock — his schedule is REAL Paris time (Drasah
22/12), never the offset game clock."""

_TZ = ZoneInfo(DEFAULT_TZ)
_rng = random.SystemRandom()


class MercenaryError(KingdomModError):
    """Base of the Chef Mercenaire errors (chef-mercenaire-v2)."""

    code = "KINGDOMS_MERCENARY_ERROR"
    message_key = "kingdoms.errors.mercenary_unexpected"


class MercenaryDisabledError(MercenaryError):
    """Raised when the Chef Mercenaire is disabled in the config."""

    code = "KINGDOMS_MERCENARY_DISABLED"
    message_key = "kingdoms.errors.mercenary_disabled"


class MercenarySeasonClosedError(MercenaryError):
    """Raised when the season is over — the Chief is gone."""

    code = "KINGDOMS_MERCENARY_SEASON_CLOSED"
    message_key = "kingdoms.errors.mercenary_season_closed"


class MercenaryNotHereError(MercenaryError):
    """Raised when the Chief is not at his stand (the classic pop rule)."""

    code = "KINGDOMS_MERCENARY_WINDOW"
    message_key = "kingdoms.errors.mercenary_window"


class MercenaryNoMarketError(MercenaryError):
    """Raised when no live table exists (nothing was drawn)."""

    code = "KINGDOMS_MERCENARY_NO_MARKET"
    message_key = "kingdoms.errors.mercenary_no_market"


class MercenaryMarketClosedError(MercenaryError):
    """Raised when the market is closed."""

    code = "KINGDOMS_MERCENARY_CLOSED"
    message_key = "kingdoms.errors.mercenary_closed"


class MercenaryLotNotFoundError(MercenaryError):
    """Raised when the asked civilization is not on today's table."""

    code = "KINGDOMS_MERCENARY_LOT_NOT_FOUND"
    message_key = "kingdoms.errors.mercenary_lot_not_found"


class MercenarySoldError(MercenaryError):
    """Raised when the contract just left with another buyer (bought =
    bought, one civ one kingdom)."""

    code = "KINGDOMS_MERCENARY_SOLD"
    message_key = "kingdoms.errors.mercenary_sold"


class MercenaryInsufficientPurseError(MercenaryError):
    """Raised when the purse cannot afford the contract."""

    code = "KINGDOMS_MERCENARY_INSUFFICIENT_PURSE"
    message_key = "kingdoms.errors.mercenary_insufficient_purse"


class MercenaryAlreadyHeldError(MercenaryError):
    """Raised when the civ is already under an active contract (the
    exclusivity rule — one civ, one kingdom, until the uses run out)."""

    code = "KINGDOMS_MERCENARY_ALREADY_HELD"
    message_key = "kingdoms.errors.mercenary_already_held"


class MercenaryService:
    """The peddler's engine: the table, the pop, the contracts."""

    def __init__(
        self,
        store: KingdomStore,
        config: KingdomSeasonConfig,
        kingdoms: Any,
    ) -> None:
        """Store the seams: the documents and the season config."""
        self._store = store
        self._config = config
        self._kingdoms = kingdoms

    @property
    def settings(self) -> MercenarySettings:
        """The Chef Mercenaire settings block of the season config."""
        return self._config.mercenary

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------

    async def market(self) -> dict[str, Any] | None:
        """Return the season's market document (None when none lives)."""
        season = await self._kingdoms.current_season()
        doc = None if season is None else season.mercenary_market
        return dict(doc) if doc else None

    async def lord(self, player_id: str) -> LordModel:
        """Return the player's ACTIVE lord document or raise."""
        lord = next(
            (item for item in await self._kingdoms.lords() if item.id == player_id),
            None,
        )
        if lord is None or lord.left or lord.kingdom_id is None:
            raise NotEnrolledError("the player belongs to no kingdom of the current season")
        return lord

    async def active_contract_civs(self) -> set[str]:
        """The civs exclusive to a kingdom — every ACTIVE contract's civ."""
        taken: set[str] = set()
        for kingdom in await self._kingdoms.kingdoms():
            for contract in list(getattr(kingdom, "mercenary_contracts", None) or []):
                if int(getattr(contract, "uses_left", 0) or 0) > 0:
                    taken.add(str(getattr(contract, "civ", "")))
        return taken

    # ------------------------------------------------------------------
    # The stand's state (the convergence pass)
    # ------------------------------------------------------------------

    async def ensure_market(self, *, now: datetime | None = None) -> dict[str, Any] | None:
        """Converge the Chief's state; return the OPEN table or None.

        Idempotent, replay-safe: BETA redraws the table every REAL
        Paris day and stays open; CLASSIC checks the weekly pop (picked
        once per ISO week, stored on the season) — inside the stay the
        pop's table lives, outside it the last table closes and the
        Chief is not here.
        """
        season = await self._kingdoms.current_season()
        if season is None or season.finished:
            return None
        settings = self.settings
        if not settings.enabled:
            return None
        moment = (now or datetime.now(UTC)).astimezone(_TZ)
        today = moment.date().isoformat()
        beta = bool(getattr(season, "beta_name", None) or getattr(season, "beta_start_at", None))
        existing = season.mercenary_market
        if beta:
            if (
                existing
                and not existing.get("closed", False)
                and existing.get("mode") == "beta"
                and str(existing.get("date", "")) == today
            ):
                return dict(existing)
            return await self._draw_table(season, mode="beta", moment=moment, closes_at=None)
        # the classic pop: one random arrival per ISO week
        iso = moment.date().isocalendar()
        week_key = f"{int(iso[0])}-W{int(iso[1]):02d}"
        pop = dict(getattr(season, "mercenary_pop", None) or {})
        if str(pop.get("week", "")) != week_key:
            pop = self._pick_pop(week_key, moment)
            season.mercenary_pop = pop
            await self._store.upsert_season(season.to_mongo())
        arrival = int(pop.get("arrival", 0) or 0)
        stay = int(pop.get("duration", 0) or 0) * 60
        now_ts = int(moment.timestamp())
        if not arrival or not stay or not (arrival <= now_ts < arrival + stay):
            # the Chief is not here — the last table closes behind him
            if existing and not existing.get("closed", False):
                existing["closed"] = True
                existing["closed_at"] = now_ts
                season.mercenary_market = existing
                await self._store.upsert_season(season.to_mongo())
            return None
        if existing and not existing.get("closed", False) and int(existing.get("pop_id", 0) or 0) == arrival:
            return dict(existing)  # the pop's table lives
        return await self._draw_table(
            season, mode="classic", moment=moment, closes_at=arrival + stay, pop_id=arrival
        )

    def _pick_pop(self, week_key: str, moment: datetime) -> dict[str, Any]:
        """Draw the week's pop: one random day, arrival 20h-03h, 1-2h stay.

        The day is drawn in the REMAINING week (a late-week pick never
        lands in the past — the players of a running week always have
        their chance), the arrival anywhere in the 20h-03h span, the
        stay between the configured bounds. No one is told.
        """
        settings = self.settings
        day_offset = _rng.randint(0, max(0, 6 - moment.weekday()))
        day = moment.date() + timedelta(days=day_offset)
        anchor = datetime(
            day.year,
            day.month,
            day.day,
            int(settings.pop_window_start_hour),
            0,
            tzinfo=_TZ,
        )
        minutes_in = _rng.randint(0, max(0, int(settings.pop_window_span_hours) * 60 - 1))
        duration = _rng.randint(
            int(settings.pop_stay_min_minutes), int(settings.pop_stay_max_minutes)
        )
        return {
            "week": week_key,
            "arrival": int(anchor.timestamp()) + minutes_in * 60,
            "duration": duration,
        }

    async def _draw_table(
        self,
        season: Any,
        *,
        mode: str,
        moment: datetime,
        closes_at: int | None,
        pop_id: int | None = None,
    ) -> dict[str, Any]:
        """Draw the Chief's table — NEVER the same twice (Drasah 22/12).

        Five civs from the catalogue minus the civs under ACTIVE
        contracts (married civs are offerable), each at a random price
        in the configured bounds with no logic, carrying 1-2 uses —
        the rare-uses jackpot at its configured chance.
        """
        settings = self.settings
        taken = await self.active_contract_civs()
        pool = [civ.key for civ in self._config.civilizations if civ.key not in taken]
        drawn = _rng.sample(pool, min(int(settings.pool_size), len(pool)))
        lots: list[dict[str, Any]] = []
        for civ in drawn:
            if _rng.random() < float(settings.uses_rare_chance):
                uses = int(settings.uses_rare)
            else:
                uses = _rng.randint(int(settings.uses_min), int(settings.uses_max))
            lots.append(
                {
                    "civ": civ,
                    "price": _rng.randint(int(settings.price_min), int(settings.price_max)),
                    "uses": uses,
                    "sold": False,
                }
            )
        doc: dict[str, Any] = {
            "id": "m-" + moment.strftime("%Y%m%d-%H%M%S"),
            "mode": mode,
            "date": moment.date().isoformat(),
            "pop_id": pop_id,
            "opened_at": int(moment.timestamp()),
            "closes_at": closes_at,
            "closed": False,
            "closed_at": None,
            "lots": lots,
        }
        season.mercenary_market = doc
        await self._store.upsert_season(season.to_mongo())
        logger.info(
            "kingdoms: the Chief's table %s drawn (%d lots, %s)",
            doc["id"],
            len(lots),
            mode,
        )
        return dict(doc)

    # ------------------------------------------------------------------
    # The purchase (bought = bought)
    # ------------------------------------------------------------------

    async def buy_contract(
        self,
        player_id: str,
        civ_key: str,
        *,
        now: datetime | None = None,
    ) -> tuple[Any, dict[str, Any]]:
        """Sign one contract: debit the purse, hand the civ to the kingdom.

        The signing lord's PERSONAL purse pays the table's price; the
        contract belongs to his KINGDOM (exclusivity while the uses
        live). The lot leaves the table — bought is bought, no one
        else can buy it.
        """
        season = await self._kingdoms.current_season()
        if season is None:
            raise NoSeasonError("no season is running")
        if season.finished:
            raise MercenarySeasonClosedError("the season is over — the Chief is gone")
        if not self.settings.enabled:
            raise MercenaryDisabledError("the Chef Mercenaire is disabled")
        doc = await self.ensure_market(now=now)
        if doc is None:
            raise MercenaryNotHereError("the Chief is not at his stand")
        lot = next(
            (
                item
                for item in doc.get("lots", [])
                if str(item.get("civ")) == str(civ_key) and not bool(item.get("sold"))
            ),
            None,
        )
        if lot is None:
            if any(str(item.get("civ")) == str(civ_key) for item in doc.get("lots", [])):
                raise MercenarySoldError("this contract just left with another buyer")
            raise MercenaryLotNotFoundError(f"the asked civilization is not on the table: {civ_key}")
        lord = await self.lord(player_id)
        price = int(lot.get("price", 0) or 0)
        if int(lord.purse) < price:
            raise MercenaryInsufficientPurseError(
                "the purse cannot afford this contract",
                price=str(price),
                purse=str(lord.purse),
            )
        kingdom = next(
            (
                item
                for item in await self._kingdoms.kingdoms()
                if str(item.id) == str(lord.kingdom_id)
            ),
            None,
        )
        if kingdom is None:
            raise NotEnrolledError("the lord's kingdom is not of the current season")
        # the exclusivity race-guard: the table's draw already excluded
        # the taken civs — a second buyer of the same tick still checks.
        taken = await self.active_contract_civs()
        if str(civ_key) in taken:
            raise MercenaryAlreadyHeldError(
                "a kingdom already holds this civilization — until its uses run out"
            )
        from botforge.mods.kingdom.models import MercenaryContractModel

        moment = (now or datetime.now(UTC)).astimezone(_TZ)
        kingdom.mercenary_contracts.append(
            MercenaryContractModel(
                civ=str(civ_key),
                uses_left=int(lot.get("uses", 0) or 0),
                price=price,
                signed_by=str(player_id),
                signed_at=moment,
            )
        )
        lot["sold"] = True
        season.mercenary_market = doc
        lord.purse = int(lord.purse) - price
        await self._store.upsert_lord(lord.to_mongo())
        await self._kingdoms.save_kingdom(kingdom)
        await self._store.upsert_season(season.to_mongo())
        logger.info(
            "kingdoms: %s signed %s for %d écu(s) (%d uses) — kingdom %s",
            player_id,
            civ_key,
            price,
            int(lot.get("uses", 0) or 0),
            str(kingdom.id),
        )
        return lord, dict(lot)

    # ------------------------------------------------------------------
    # The draft (one draft consumes one use)
    # ------------------------------------------------------------------

    async def consume_draft_use(self, lord_id: str, civ_key: str) -> int | None:
        """Consume ONE draft use of the KINGDOM's contract of the civ.

        Returns the uses left after the consumption, None when the
        lord's kingdom holds no active contract of the asked civ (the
        hand civilizations never pass here). When the uses run out the
        contract ENDS — pruned, the civ returns to the Chief's pool.
        """
        lord = next(
            (item for item in await self._kingdoms.lords() if item.id == lord_id),
            None,
        )
        if lord is None or lord.kingdom_id is None:
            return None
        kingdom = next(
            (
                item
                for item in await self._kingdoms.kingdoms()
                if str(item.id) == str(lord.kingdom_id)
            ),
            None,
        )
        if kingdom is None:
            return None
        kept: list[Any] = []
        uses_left: int | None = None
        for contract in list(getattr(kingdom, "mercenary_contracts", None) or []):
            if str(getattr(contract, "civ", "")) != str(civ_key) or uses_left is not None:
                kept.append(contract)
                continue
            left = int(getattr(contract, "uses_left", 0) or 0)
            if left <= 0:
                kept.append(contract)
                continue
            left -= 1
            uses_left = left
            if left > 0:
                contract.uses_left = left
                kept.append(contract)
            else:
                logger.info(
                    "kingdoms: the %s contract of kingdom %s ran out — the civ returns to the pool",
                    civ_key,
                    str(kingdom.id),
                )
        if uses_left is None:
            return None
        kingdom.mercenary_contracts = kept
        await self._kingdoms.save_kingdom(kingdom)
        logger.info(
            "kingdoms: %s consumed a draft use of %s (%s left)",
            lord_id,
            civ_key,
            uses_left,
        )
        return uses_left
