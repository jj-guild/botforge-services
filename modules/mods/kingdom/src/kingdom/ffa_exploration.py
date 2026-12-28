"""The Saturday FFA Exploration service (ffa-exploration-v1, Drasah 14/10/2026).

Each Saturday the bot draws a random start hour (10h-20h Paris, full
hours), announces the FFA in the Géopolitique salon 2h before — the
announcement opens the enrollments through the persistent « Aller
explorer » button. Registration is FREE (no attack budget), capped by
the Gaïa free-for-all participant ceiling (7), with the admin
parameter ``1 seigneur par royaume`` or ``libre``; a lord locked by a
fresh Explorateur purchase (marche-v2 art. 6) or by a previous FFA
no-show cannot enroll.

One single 1h15 game mixes the AI Gaïa and every participant; the
ranking comes back through the game contract (D20) as a lord-id list
best-first — the tie rule (plus petit Elo) is resolved upstream, the
mod carries no Elo yet. The rewards flow through the existing
``EventService.run_exploration`` pipeline (random Gaïa map for the
winner + graduated tech points), and a registered participant absent
from the ranking is a no-show: 72h combat lock starting at the NEXT
cycle switch.
"""
from __future__ import annotations

import logging
import random
from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any, cast
from zoneinfo import ZoneInfo

from botforge.mods.kingdom import chronicle
from botforge.mods.kingdom.attacks import LordLockedError
from botforge.mods.kingdom.events import cron_slots_between
from botforge.mods.kingdom.game_clock import game_now
from botforge.mods.kingdom.models import FFAExplorationModel
from botforge.mods.kingdom.service import KingdomModError, NoSeasonError

if TYPE_CHECKING:
    from botforge.mods.kingdom.config import KingdomSeasonConfig
    from botforge.mods.kingdom.events import EventService
    from botforge.mods.kingdom.models import LordModel
    from botforge.mods.kingdom.service import KingdomService
    from botforge.mods.kingdom.storage import KingdomStore

logger = logging.getLogger("kingdom.ffa")

# The enroll/leave answer of the toggle button.
FFA_JOINED = "joined"
FFA_LEFT = "left"


class FFAError(KingdomModError):
    """Base of the FFA Exploration errors."""

    code = "KINGDOMS_FFA_ERROR"
    message_key = "kingdoms.errors.ffa_unexpected"


class FFANotOpenError(FFAError):
    """Raised when no FFA accepts enrollments at the moment."""

    code = "KINGDOMS_FFA_NOT_OPEN"
    message_key = "kingdoms.errors.ffa_not_open"


class FFAFullError(FFAError):
    """Raised when the FFA accepts no more participant."""

    code = "KINGDOMS_FFA_FULL"
    message_key = "kingdoms.errors.ffa_full"


class FFAKingdomFullError(FFAError):
    """Raised when the kingdom already holds a slot (1/royaume mode)."""

    code = "KINGDOMS_FFA_KINGDOM_FULL"
    message_key = "kingdoms.errors.ffa_kingdom_full"


def _schedule_timezone(config: KingdomSeasonConfig) -> ZoneInfo:
    """Resolve the scheduling timezone, UTC as the safe fallback."""
    try:
        return ZoneInfo(config.events.schedule_timezone)
    except Exception:
        logger.warning("kingdom: unknown schedule timezone %r", config.events.schedule_timezone)
        return ZoneInfo("UTC")


def _aware(value: datetime) -> datetime:
    """Mongo BSON returns NAIVE datetimes — normalize to UTC.

    attaques-score-v1 fix: docs written aware come back naive from
    Mongo, and ``now >= ffa.start_at`` crashed the events loop every
    tick (TypeError naive vs aware). Normalizing at the comparison is
    defensive for every doc, old or new.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


_WEEKDAY_KEYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def _weekend_friday(now: datetime, tz: ZoneInfo) -> date:
    """The date of the week's FRIDAY — one doc per weekend (ffa-v2)."""
    local = now.astimezone(tz)
    back = (local.weekday() - 4) % 7  # Friday = 4
    return (local - timedelta(days=back)).date()


class FFAExplorationService:
    """Own the Saturday FFA Exploration state machine."""

    def __init__(
        self,
        store: KingdomStore,
        config: KingdomSeasonConfig,
        kingdoms: KingdomService,
        events: EventService,
    ) -> None:
        self._store = store
        self._config = config
        self._kingdoms = kingdoms
        self._events = events

    async def list_all(self) -> list[FFAExplorationModel]:
        """Return every FFA document through the service contract.

        The season-close Discord cleanup needs the recorded salon ids
        BEFORE the season wipe; reading the store from the cog would
        cross the mod's service boundary.
        """
        return [
            FFAExplorationModel.from_mongo(document)
            for document in await self._store.find_ffas()
        ]

    # ------------------------------------------------------------------
    # The Saturday draw and its calendar
    # ------------------------------------------------------------------
    def _doc_id(self, season_id: str, date: object) -> str:
        return f"{season_id}-ffa-{date}"

    async def _find_doc(self, doc_id: str) -> FFAExplorationModel | None:
        for document in await self._store.find_ffas():
            if document.get("_id") == doc_id:
                return FFAExplorationModel.from_mongo(document)
        return None

    async def current(self, now: datetime) -> FFAExplorationModel | None:
        """Return the weekend's FFA document, None outside a weekend draw."""
        season = await self._kingdoms.current_season()
        if season is None or season.finished:
            return None
        tz = _schedule_timezone(self._config)
        date = _weekend_friday(now, tz)
        return await self._find_doc(self._doc_id(season.id, date))

    async def draw_or_get(
        self,
        now: datetime,
        *,
        seed: int | None = None,
    ) -> FFAExplorationModel | None:
        """Draw (or return) this Saturday's FFA start hour.

        Restart-safe by persistence: the first tick of the Saturday
        draws the hour and stores the document — every later tick (and
        every restart) reads the same draw back. Returns None when the
        FFA is disabled or the season has no running Saturday FFA.
        """
        settings = self._config.events
        if not settings.ffa_enabled:
            return None
        season = await self._kingdoms.current_season()
        if season is None or season.finished or season.phase == "setup":
            return None
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        tz = _schedule_timezone(self._config)
        # ffa-exploration-v2 (Drasah 23/12): the draw covers the WHOLE
        # weekend — a day AND an hour inside the HIDDEN windows (fri
        # 18h-22h, sat 8h-22h, sun 8h-22h Paris by default). One doc per
        # weekend, keyed by its Friday — restart-safe like the v1 draw.
        friday = _weekend_friday(now, tz)
        doc_id = self._doc_id(season.id, friday.isoformat())
        existing = await self._find_doc(doc_id)
        if existing is not None:
            return existing
        windows = dict(getattr(settings, "ffa_weekday_windows", None) or {}) or {
            "fri": (18, 22),
            "sat": (8, 22),
            "sun": (8, 22),
        }
        candidates: list[datetime] = []
        for day_key, window in windows.items():
            weekday = _WEEKDAY_KEYS.get(str(day_key).lower())
            if weekday is None:
                continue
            try:
                start_h, end_h = int(window[0]), int(window[1])
            except (TypeError, ValueError):
                continue
            day = friday + timedelta(days=(weekday - 4))
            for hour in range(start_h, end_h):
                slot = datetime.combine(day, time(hour), tzinfo=tz).astimezone(UTC)
                if slot > now:
                    candidates.append(slot)
        if not candidates:
            return None  # the weekend is over — next week rolls a new doc
        generator = random.Random(seed) if seed is not None else random  # noqa: S311 - game draw, not crypto
        start_at = generator.choice(sorted(candidates))
        ffa = FFAExplorationModel(
            _id=doc_id,
            season_id=season.id,
            date=friday.isoformat(),
            start_at=start_at,
            announce_at=start_at
            - timedelta(minutes=int(settings.ffa_announce_lead_minutes)),
            one_lord_per_kingdom=bool(settings.ffa_one_lord_per_kingdom),
        )
        await self._store.upsert_ffa(ffa.to_mongo())
        logger.info(
            "kingdom: the weekend Expédition drawn — %s at %02dh (Paris, the windows stay secret)",
            start_at.astimezone(tz).strftime("%a %d"),
            start_at.astimezone(tz).hour,
        )
        return ffa

    def due_announce(self, ffa: FFAExplorationModel, now: datetime) -> bool:
        """Whether the Géopolitique card is due (the lead before the start)."""
        if ffa.announced:
            return False
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        return now >= _aware(ffa.announce_at)

    async def mark_announced(self, ffa: FFAExplorationModel) -> FFAExplorationModel:
        """Flag the FFA as announced — enrollments open from now on."""
        ffa.announced = True
        await self._store.upsert_ffa(ffa.to_mongo())
        return ffa

    async def record_salon(self, ffa: FFAExplorationModel, channel_id: int) -> FFAExplorationModel:
        """Store the ephemeral FFA salon ref (restructuration-serveur-v1 c).

        When the FFA manifests, the events loop opens a dedicated salon
        (next to « Déclarer une attaque ») — the ref rides the document
        so the start message and the end-of-FFA purge route by id, never
        by name lookup.
        """
        ffa.salon_id = str(int(channel_id))
        await self._store.upsert_ffa(ffa.to_mongo())
        return ffa

    def due_start(self, ffa: FFAExplorationModel, now: datetime) -> bool:
        """Whether the FFA game is due to start."""
        if ffa.started or ffa.finished:
            return False
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        return now >= _aware(ffa.start_at)

    # ------------------------------------------------------------------
    # Enrollments (the « Aller explorer » button)
    # ------------------------------------------------------------------
    async def enroll(
        self,
        player_id: str,
        *,
        now: datetime | None = None,
    ) -> tuple[str, FFAExplorationModel]:
        """Reserve (or release) one FFA slot — a toggle, first come first served.

        Drasah's open point (withdrawals): the executor's proposal is a
        TOGGLE — clicking « Aller explorer » again before the start
        RELEASES the slot, so a withdrawer never blocks a seat.
        """
        timestamp = now or game_now()
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=UTC)
        ffa = await self.current(timestamp)
        # ffa-exploration-v2 (Drasah 23/12): the enrollments open WITH
        # the salon at the drawn hour — on the spot, in the urgency —
        # and a latecomer may still embark until the result settles.
        if (
            ffa is None
            or not ffa.started
            or ffa.finished
        ):
            raise FFANotOpenError("no FFA Exploration accepts enrollments right now")
        lords = {item.id: item for item in await self._kingdoms.lords()}
        lord = lords.get(player_id)
        if lord is None or lord.kingdom_id is None or lord.left:
            raise FFANotOpenError("the player belongs to no kingdom of the current season")
        # The button toggles: a second click releases the slot.
        if player_id in ffa.participants:
            ffa.participants = [p for p in ffa.participants if p != player_id]
            await self._store.upsert_ffa(ffa.to_mongo())
            await chronicle.record(
                lord,
                chronicle.KIND_FFA_LEFT,
                now=timestamp,
                store=self._store,
                date=str(ffa.date),
            )
            logger.info("kingdom: %s leaves the FFA Exploration of %s", player_id, ffa.date)
            return FFA_LEFT, ffa
        # marche-v2 art. 6: a lord sent exploring (48h lock) may
        # NOT enroll in the FFA — same rule as the Gaïa free-for-all.
        if lord.exploration_locked_until is not None and lord.exploration_locked_until > int(
            timestamp.timestamp()
        ):
            raise LordLockedError("the lord is locked by the exploration (marche-v2 art. 6)")
        # ffa-exploration-v1: a previous no-show stays locked out.
        if lord.ffa_locked_until is not None and lord.ffa_locked_until > int(
            timestamp.timestamp()
        ):
            raise LordLockedError("the lord is locked by a missed FFA (ffa-exploration-v1)")
        # ffa-v2 tranche B : le 1er declared est l'HÔTE — lui seul
        # héberge la partie et renseigne l'ID.
        if not ffa.host_lord_id:
            ffa.host_lord_id = player_id
        if len(ffa.participants) >= self._max_participants():
            raise FFAFullError("the FFA Exploration is full")
        self._refuse_second_kingdom_slot(lord, ffa, lords)
        ffa.participants = [*ffa.participants, player_id]
        await self._store.upsert_ffa(ffa.to_mongo())
        await chronicle.record(
            lord,
            chronicle.KIND_FFA_JOINED,
            now=timestamp,
            store=self._store,
            date=str(ffa.date),
        )
        logger.info(
            "kingdom: %s takes the FFA Exploration slot of %s", player_id, ffa.date
        )
        return FFA_JOINED, ffa

    def _refuse_second_kingdom_slot(
        self,
        lord: LordModel,
        ffa: FFAExplorationModel,
        lords: dict[str, LordModel],
    ) -> None:
        """Refuse a second slot for the same kingdom in 1/royaume mode."""
        if not ffa.one_lord_per_kingdom:
            return
        for participant in ffa.participants:
            other = lords.get(participant)
            if other is not None and other.kingdom_id == lord.kingdom_id:
                raise FFAKingdomFullError("the kingdom already holds an FFA Exploration slot")

    def _max_participants(self) -> int:
        return int(self._config.attacks.gaia_max_participants)


    # ----------------------------------------------------------------
    # ffa-exploration-v2 tranche B (Drasah 23/12) : l'ID de la partie et
    # le litige du résultat — la confiance d'abord.
    # ----------------------------------------------------------------

    async def record_game_id(
        self,
        player_id: str,
        value: str,
        *,
        now: datetime | None = None,
    ) -> FFAExplorationModel:
        """Renseigner l'ID de la partie — l'hôte d'abord, puis
        quiconque après la grâce de 5 minutes (le backup de
        Drasah : jamais un salon bloqué par un hôte absent)."""
        timestamp = now or game_now()
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=UTC)
        ffa = await self.current(timestamp)
        if (
            ffa is None
            or not ffa.started
            or ffa.finished
            or player_id not in ffa.participants
        ):
            raise FFAError("only a participant of the live Expedition may set the game ID")
        opens = _aware(ffa.id_opens_at) if ffa.id_opens_at else None
        if str(ffa.host_lord_id) != player_id and (opens is None or timestamp < opens):
            raise FFAError("the host alone may set the game ID until the grace opens")
        value = str(value).strip()[:100]
        if not value:
            raise FFAError("the game ID is empty")
        ffa.game_id = value
        await self._store.upsert_ffa(ffa.to_mongo())
        return ffa

    def id_open_to_all(self, ffa: FFAExplorationModel, now: datetime) -> bool:
        """La saisie de l'ID est-elle ouverte à tous (la grâce passée) ?"""
        if not ffa.id_opens_at:
            return False
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        return now >= _aware(ffa.id_opens_at)

    async def declare_result(
        self,
        player_id: str,
        ranking: list[str],
        *,
        now: datetime | None = None,
    ) -> tuple[str, FFAExplorationModel]:
        """Déclarer le classement — la PREMIÈRE déclaration est la
        vérité (les lots coulent dessus, la confiance de Drasah) ;
        une déclaration IDENTIQUE la confirme, une déclaration
        DIFFÉRENTE ouvre le litige (gel, l'admin tranche)."""
        timestamp = now or game_now()
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=UTC)
        ffa = await self.current(timestamp)
        if (
            ffa is None
            or not ffa.started
            or player_id not in ffa.participants
            or (ffa.finished and ffa.result_status != "declared")
        ):
            raise FFAError("only a participant may declare the Expedition's result")
        ranking = [str(item) for item in ranking if str(item).strip()][:10]
        if not ranking:
            raise FFAError("the declared ranking is empty")
        if not ffa.result_status:
            ffa.result_ranking = ranking
            ffa.result_declared_by = player_id
            ffa.result_declared_at = timestamp
            ffa.result_status = "declared"
            await self._store.upsert_ffa(ffa.to_mongo())
            # la vérité coule : le pipeline historique distribue les lots
            await self.ingest_result(ranking, now=timestamp)
            return "declared", ffa
        if [str(item) for item in ffa.result_ranking] == ranking:
            ffa.result_status = "confirmed"
            await self._store.upsert_ffa(ffa.to_mongo())
            return "confirmed", ffa
        ffa.result_status = "disputed"
        ffa.disputed_by = player_id
        await self._store.upsert_ffa(ffa.to_mongo())
        return "disputed", ffa

    def due_close(self, ffa: FFAExplorationModel, now: datetime) -> bool:
        """Le salon peut-il se refermer ? La grâce de 15 minutes sans
        contestation, ou une confirmation expresse ; un litige attend
        l'admin (la vérité coule dès la première déclaration, la
        contestation reste possible jusqu'au verdict)."""
        if ffa.result_status == "disputed":
            return False  # le litige attend l'admin
        if ffa.result_status in ("confirmed", "ruled"):
            return True
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        declared = ffa.result_declared_at
        if ffa.result_status == "declared" and declared is not None:
            grace = int(getattr(self._config.events, "ffa_result_grace_minutes", 15))
            return now >= _aware(declared) + timedelta(minutes=grace)
        if ffa.result_status or not ffa.finished:
            return False
        # aucune déclaration (le game contract a tranché) : le salon meurt
        # comme en v1 — les résultats admin-tranchés ferment sec.
        return True

    def _ranking_techs(self, ranking: list[str]) -> dict[str, int]:
        """Les ⚙️ d'un classement — le palier du lot (ffa-lots-v1)."""
        from botforge.mods.kingdom.events import ffa_reward_tier

        tier = ffa_reward_tier(self._config.events, len(ranking))
        rewards = {k: int(tier["other"][0]) for k in ranking}
        for index, key in enumerate(("first", "second", "third")):
            if len(ranking) > index:
                rewards[ranking[index]] = int(tier[key][0])
        return rewards

    async def rule_dispute(
        self,
        ranking: list[str],
        *,
        now: datetime | None = None,
    ) -> tuple[str, FFAExplorationModel]:
        """⚖️ Trancher le litige (l'admin) — la vérité arbitrale remplace
        la déclarée. Les ⚙️ déjà versées sont re-débitées au plus juste
        (plancher zéro, la banque ne descend jamais sous terre) et les
        manquantes recréditées ; la MAP remise au vainqueur initial
        reste en sa main — l'arbitrage humain l'ajuste par la console
        de compensation (le geste manuel du mod existe déjà)."""
        timestamp = now or game_now()
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=UTC)
        ffa = await self.current(timestamp)
        if ffa is None or ffa.result_status != "disputed":
            raise FFAError("no disputed Expedition awaits a ruling")
        ranking = [str(item) for item in ranking if str(item).strip()][:10]
        if not ranking:
            raise FFAError("the ruled ranking is empty")
        if ranking == [str(item) for item in ffa.ranking]:
            ffa.result_status = "confirmed"
            await self._store.upsert_ffa(ffa.to_mongo())
            return "confirmed", ffa
        # le re-crédit au plus juste : la différence des deux formules
        old_techs = self._ranking_techs([str(x) for x in ffa.ranking])
        new_techs = self._ranking_techs(ranking)
        for kingdom_id in set(old_techs) | set(new_techs):
            delta = int(new_techs.get(kingdom_id, 0)) - int(old_techs.get(kingdom_id, 0))
            if delta == 0:
                continue
            kingdom = next(
                (k for k in await self._kingdoms.kingdoms() if str(k.id) == str(kingdom_id)),
                None,
            )
            if kingdom is None:
                continue
            bank = int(getattr(kingdom, "tech_points_bank", 0) or 0)
            if delta > 0:
                kingdom.tech_points_bank = bank + delta
            else:
                kingdom.tech_points_bank = max(0, bank + delta)
            await self._store.upsert_kingdom(kingdom.to_mongo())
        # les 🪙 au plus juste aussi : la position de chaque seigneur
        # dans l'ancien et le nouveau classement décide de son dû.
        from botforge.mods.kingdom.events import ffa_reward_tier

        old_positions = {str(pid): i for i, pid in enumerate(ffa.ranking)}

        def _key_at(index: int) -> str:
            return (
                "first" if index == 0
                else "second" if index == 1
                else "third" if index == 2
                else "other"
            )

        new_tier = ffa_reward_tier(self._config.events, len(ranking))
        lords_by_id = {str(item.id): item for item in await self._kingdoms.lords()}
        for index, lord_id in enumerate(ranking):
            old_index = old_positions.get(str(lord_id))
            if old_index is None:
                continue  # pas dans l'ancien classement — l'admin arbitre à la main
            delta = int(new_tier[_key_at(index)][1]) - int(new_tier[_key_at(old_index)][1])
            if delta == 0:
                continue
            lord = lords_by_id.get(str(lord_id))
            if lord is None:
                continue
            purse = int(getattr(lord, "purse", 0) or 0)
            lord.purse = max(0, purse + delta)
            await self._store.upsert_lord(lord.to_mongo())
        ffa.ranking = ranking
        ffa.result_status = "ruled"
        ffa.resolved_at = timestamp
        await self._store.upsert_ffa(ffa.to_mongo())
        logger.info(
            "kingdom: l'Expédition de %s — le litige est tranché (%d rangé(s))",
            ffa.date,
            len(ranking),
        )
        return "ruled", ffa
    def max_participants(self) -> int:
        """Return the FFA participant ceiling (the Gaïa free-for-all cap, 7).

        Exposed for the panel views and the join button notes.
        """
        return self._max_participants()

    # ------------------------------------------------------------------
    # The game start and the result ingestion (D20)
    # ------------------------------------------------------------------
    async def start_due(
        self,
        now: datetime | None = None,
    ) -> FFAExplorationModel | None:
        """Flip the due FFA to started; return it when it just started."""
        timestamp = now or game_now()
        ffa = await self.current(timestamp)
        if ffa is None or not self.due_start(ffa, timestamp):
            return None
        ffa.started = True
        # ffa-v2 tranche B : la grâce de l'ID (5 min sans hôte → saisie ouverte à tous)
        ffa.id_opens_at = (now or game_now()) + timedelta(minutes=int(self._config.events.ffa_host_id_grace_minutes))
        await self._store.upsert_ffa(ffa.to_mongo())
        logger.info("kingdom: FFA Exploration of %s starts (%d participant(s))", ffa.date, len(ffa.participants))
        return ffa

    async def ingest_result(
        self,
        ranking: list[str],
        *,
        now: datetime | None = None,
    ) -> FFAExplorationModel:
        """Apply the game contract's ranking (lord ids best-first).

        The rewards flow through ``EventService.run_exploration`` with
        the KINGDOM ranking (a kingdom ranks as its best lord, deduped
        — the mod has no per-lord treasury). Every registered
        participant absent from the ranking is a no-show: 72h combat
        lock starting at the NEXT cycle switch (the lock lands in the
        future by construction — a no-show on Saturday is locked from
        the following Sunday 23:30).
        """
        timestamp = now or game_now()
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=UTC)
        ffa = await self.current(timestamp)
        if ffa is None:
            raise NoSeasonError("no FFA Exploration document to resolve")
        if ffa.finished:
            return ffa  # idempotent replay
        ffa.ranking = list(ranking)
        ffa.no_shows = [p for p in ffa.participants if p not in ffa.ranking]
        ffa.finished = True
        ffa.resolved_at = timestamp
        await self._store.upsert_ffa(ffa.to_mongo())
        # Kingdom ranking: a kingdom ranks as its best lord.
        lords = {item.id: item for item in await self._kingdoms.lords()}
        kingdom_ranking: list[str] = []
        for lord_id in ffa.ranking:
            lord = lords.get(lord_id)
            if lord is None or lord.kingdom_id is None or lord.kingdom_id in kingdom_ranking:
                continue
            kingdom_ranking.append(lord.kingdom_id)
        report = await self._events.run_exploration(kingdom_ranking)
        # ffa-lots-v1 (Drasah 23/12) : les 🪙 coulent dans les BOURSES
        # des seigneurs classés — le lot personnel, selon le palier.
        from botforge.mods.kingdom.events import ffa_reward_tier

        tier = ffa_reward_tier(self._config.events, len(ffa.ranking))
        for index, lord_id in enumerate(ffa.ranking):
            key = (
                "first" if index == 0
                else "second" if index == 1
                else "third" if index == 2
                else "other"
            )
            coins = int(tier[key][1])
            if coins <= 0:
                continue
            lord = lords.get(str(lord_id))
            if lord is None:
                continue
            lord.purse = int(getattr(lord, "purse", 0) or 0) + coins
            await self._store.upsert_lord(lord.to_mongo())
        logger.info(
            "kingdom: FFA Exploration of %s resolved — rewards %s, no-shows %s",
            ffa.date,
            report.get("rewards"),
            ffa.no_shows,
        )
        # Seigneurie V2 (Drasah 15/10): the result shows on EVERY
        # participant's own chronicle — rank + reward for the ranked,
        # no-show for the absent (they clicked the enroll button).
        rewards = {str(key): int(value) for key, value in dict(cast(Any, report.get("rewards")) or {}).items()}
        kingdom_ranks = {
            kingdom_id: index + 1 for index, kingdom_id in enumerate(kingdom_ranking)
        }
        for lord_id in ffa.ranking:
            lord = lords.get(lord_id)
            if lord is None:
                continue
            await chronicle.record(
                lord,
                chronicle.KIND_FFA_RESULT,
                now=timestamp,
                store=self._store,
                date=str(ffa.date),
                rank=str(kingdom_ranks.get(str(lord.kingdom_id), 0)),
                reward=str(rewards.get(str(lord.kingdom_id), 0)),
            )
        # The no-show lock: 72h starting at the NEXT cycle switch.
        lock_until = await self._no_show_lock_until(timestamp)
        for lord_id in ffa.no_shows:
            lord = lords.get(lord_id)
            if lord is None:
                continue
            lord.ffa_locked_until = int(lock_until.timestamp())
            await self._store.upsert_lord(lord.to_mongo())
            await chronicle.record(
                lord,
                chronicle.KIND_FFA_RESULT,
                now=timestamp,
                store=self._store,
                date=str(ffa.date),
                rank="no-show",
                reward="0",
            )
            logger.info(
                "kingdom: %s missed the FFA — locked until %s",
                lord_id,
                lock_until.isoformat(),
            )
        return ffa

    async def _no_show_lock_until(self, now: datetime) -> datetime:
        """Compute the next cycle switch plus the configured lock hours."""
        tz = _schedule_timezone(self._config)
        slots = cron_slots_between(
            self._config.events.cycle_cron, now, now + timedelta(days=8), tz
        )
        base = slots[0] if slots else now
        return base + timedelta(hours=self._config.events.ffa_no_show_lock_hours)
