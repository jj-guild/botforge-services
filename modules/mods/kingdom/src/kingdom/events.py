"""Kingdom mod weekly events service (P4.2 port, #368 T5).

The weekly cron machinery (the attack service's calendar seams) plus
the EventService orchestrator: the cycle switch with the Lord's Day
(new Gaia maps, marriage points, alliances recomputation), the age
switch, the Saturday exploration FFA rewards, the beta weekend slots
and the restart-safe ``run_due`` replay. The schedule is recomputed
from the season start, so a restart never loses an event.
"""
from __future__ import annotations

import logging
import random
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, time, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from botforge.mods.kingdom.beta_weekend import (
    _utc,
    apply_beta_preset,
    beta_lords_day_window,
    beta_started,
)
from botforge.mods.kingdom.game_clock import game_now
from botforge.mods.kingdom.territories import (
    MapPoolExhaustedError,
    TerritoryService,
)

if TYPE_CHECKING:  # pragma: no cover — import cycles never at runtime
    from botforge.mods.kingdom.attacks import AttackService
    from botforge.mods.kingdom.config import KingdomSeasonConfig
    from botforge.mods.kingdom.diplomacy import DiplomacyService
    from botforge.mods.kingdom.models import KingdomModel, SeasonState, ShowMatchModel
    from botforge.mods.kingdom.service import KingdomService
    from botforge.mods.kingdom.storage import KingdomStore

logger = logging.getLogger("kingdom.events")

_CRON_DAYS: dict[str, int] = {
    "MON": 0,
    "TUE": 1,
    "WED": 2,
    "THU": 3,
    "FRI": 4,
    "SAT": 5,
    "SUN": 6,
}


def weekly_cron_parts(cron: str) -> tuple[int, int, int]:
    """Public read of a weekly cron as ``(minute, hour, weekday)``.

    machine-temps-v4 (Drasah 20/11): the time machine's rhythm labels
    (« cycle chaque dimanche 23h30 ») derive from the SAME parse as the
    scheduler — a display that re-hardcodes the schedule would drift
    the moment an admin moves a slot. ``weekday`` uses datetime's
    Monday=0 convention (0=Monday … 6=Sunday).
    """
    return _parse_weekly_cron(cron)


def _parse_weekly_cron(cron: str) -> tuple[int, int, int]:
    """Parse a weekly ``m h * * DAY`` cron into (minute, hour, weekday).

    Only the weekly shape is supported (the Season II schedules are
    weekly): anything else is a configuration error and fails loudly
    rather than silently skipping the events.
    """
    parts = cron.split()
    if len(parts) != 5 or parts[2] != "*" or parts[3] != "*":
        raise ValueError(f"only weekly crons (m h * * DAY) are supported: {cron!r}")
    day = _CRON_DAYS.get(parts[4].upper())
    if day is None or not parts[0].isdigit() or not parts[1].isdigit():
        raise ValueError(f"invalid weekly cron: {cron!r}")
    minute, hour = int(parts[0]), int(parts[1])
    if minute > 59 or hour > 23:
        raise ValueError(f"invalid weekly cron time: {cron!r}")
    return minute, hour, day


def _schedule_timezone(config: KingdomSeasonConfig) -> ZoneInfo:
    """Resolve the scheduling timezone, UTC as the safe fallback."""
    try:
        return ZoneInfo(config.events.schedule_timezone)
    except Exception:
        logger.warning(
            "kingdom: unknown schedule timezone %r - falling back to UTC",
            config.events.schedule_timezone,
        )
        return ZoneInfo("UTC")


def cron_slots_between(
    cron: str,
    after: datetime,
    before: datetime,
    tz: ZoneInfo,
) -> list[datetime]:
    """Return every UTC slot of the weekly cron in ``(after, before]``.

    Drasah's cadence rule (2026-10-11): the first switch lands on the
    FIRST calendar occurrence of the cron day after the season start —
    a season started Saturday gets its first cycle the very next
    Sunday 23:30, no full week of dead time.
    """
    minute, hour, weekday = _parse_weekly_cron(cron)
    if after.tzinfo is None:
        after = after.replace(tzinfo=UTC)
    if before.tzinfo is None:
        before = before.replace(tzinfo=UTC)
    slots: list[datetime] = []
    day = after.astimezone(tz).date()
    last = before.astimezone(tz).date()
    while day <= last:
        if day.weekday() == weekday:
            slot = datetime.combine(day, time(hour, minute), tzinfo=tz).astimezone(UTC)
            if after < slot <= before:
                slots.append(slot)
        day += timedelta(days=1)
    return slots




def lords_day_window(
    config: KingdomSeasonConfig,
    now: datetime,
) -> tuple[datetime, datetime] | None:
    """Return the active Lord's Day window around ``now``, if any.

    The window opens at the weekly cycle slot (Sunday 23:30 by default,
    ``events.cycle_cron``) and closes the NEXT day at
    ``events.lords_day_end_hour`` (Monday 10:00) in the schedule
    timezone. Inside the window an attack cannot be PLAYED: the attack
    service uses this helper to block executions while still accepting
    a declaration whose execution lands after the window (Drasah's
    attack-vs-declaration distinction).
    """
    tz = _schedule_timezone(config)
    minute, hour, weekday = _parse_weekly_cron(config.events.cycle_cron)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    local = now.astimezone(tz)
    for back in range(7):
        day = local.date() - timedelta(days=back)
        if day.weekday() != weekday:
            continue
        start = datetime.combine(day, time(hour, minute), tzinfo=tz).astimezone(UTC)
        if start > now:
            continue
        end = datetime.combine(
            day + timedelta(days=1), time(config.events.lords_day_end_hour, 0), tzinfo=tz
        ).astimezone(UTC)
        return (start, end) if now < end else None
    return None




def active_lords_day_window(
    config: KingdomSeasonConfig,
    season: SeasonState,
    now: datetime,
) -> tuple[datetime, datetime] | None:
    """Return the calendar Lord's Day window, suppressed on the end slot.

    Drasah's endcycle rule (2026-10-11): the endcycle's own Sunday is a
    NORMAL switch (budgets, maps, alliances), but the season's LAST
    Sunday carries NO Lord's Day window — the verdict applies at 23:59
    instead. A finished season never reopens a calendar window either.
    The forced test window is handled separately by the attack service.

    beta-weekend-v1: on a beta season the explicit plan REPLACES the
    calendar — each consumed cycle slot opens its short window (2h),
    the crons are ignored.
    """
    if season.beta_name:
        if season.finished:
            return None
        return beta_lords_day_window(season, now)
    if season.finished:
        return None
    window = lords_day_window(config, now)
    if window is None:
        return None
    tz = _schedule_timezone(config)
    # The window's opening slot is the last cycle slot before ``now``
    # (the next one sits a week later, past the window's end); when the
    # season already consumed its ``weeks`` slots the opening slot was
    # the END one — no window before the 23:59 verdict.
    slots = cron_slots_between(config.events.cycle_cron, season.started_at, now, tz)
    if len(slots) >= config.weeks:
        return None
    return window




def next_cron_slot(
    config: KingdomSeasonConfig, cron: str, now: datetime
) -> datetime | None:
    """The next occurrence of a weekly cron after ``now`` (machine-temps-v3).

    The time machine's info lines read the SAME schedule the replays
    run on (``cron_slots_between``) — never a re-derived copy: the
    panel's « prochain cycle » always matches what ``run_due`` will do.
    """
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    slots = cron_slots_between(cron, now, now + timedelta(days=8), _schedule_timezone(config))
    return slots[0] if slots else None


def verdict_slot(
    config: KingdomSeasonConfig, season: SeasonState, now: datetime
) -> datetime | None:
    """The season's verdict instant (the last cycle slot + 29 minutes).

    The END slot is the season's ``weeks``-th cycle slot (Drasah's
    endcycle rule): no Lord's Day window, the verdict applies at 23:59
    (the slot plus 29 minutes). None when the verdict's slot already
    sits in the past (applied or replaying right now).
    """
    tz = _schedule_timezone(config)
    start = season.started_at if season.started_at.tzinfo else season.started_at.replace(tzinfo=UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    slots = cron_slots_between(config.events.cycle_cron, start, now, tz)
    consumed = len(slots)
    if consumed >= config.weeks:
        return None
    upcoming = cron_slots_between(
        config.events.cycle_cron, slots[-1] if slots else start, start + timedelta(weeks=config.weeks + 2), tz
    )
    remaining = upcoming[: config.weeks - consumed]
    if not remaining:
        return None
    end = remaining[-1]
    return end + timedelta(minutes=29)


# ---------------------------------------------------------------------------
# The orchestrator (P4.2 port: the cycle/age/end switches + the FFA rewards)
# ---------------------------------------------------------------------------
class SeasonExhaustedError(MapPoolExhaustedError):
    """Raised when Gaia cannot receive the Lord's Day maps (D31).

    The season stops automatically: the caller announces the end and
    hands over to the closing report (T8).
    """

    code = "KINGDOMS_SEASON_EXHAUSTED"
    message_key = "kingdoms.errors.season_exhausted"


class BetaSeasonStartedError(ValueError):
    """Raised when a beta is armed on a season that already started.

    saison-mode-lock-v1 (Drasah 05/11, live report « attaque synfoni
    en retard »): the format of a season is FROZEN once it starts —
    arming a beta mid-season left the attacks declared before the arm
    at the normal pace and the ones after at the beta pace. Changing
    the format requires restarting the season from scratch.
    """


class EventService:
    """The weekly event orchestrator (reference §15-§17)."""

    def __init__(
        self,
        store: KingdomStore,
        config: KingdomSeasonConfig,
        kingdoms_service: KingdomService,
        territory_service: TerritoryService,
        attacks_service: AttackService,
        diplomacy_service: DiplomacyService | None = None,
    ) -> None:
        """Store the seams of the orchestrated services.

        ``diplomacy_service`` powers the Lord's Day alliance
        recomputation (D51): every cycle switch recomputes the playable
        civilizations from the territories and marriages. It stays
        optional so older wirings (and the tests) keep working.
        """
        self._store = store
        self._config = config
        self._kingdoms = kingdoms_service
        self._territories = territory_service
        self._attacks = attacks_service
        self._diplomacy = diplomacy_service
        # beta-weekend-v1 (Drasah 17/10): process-local flag — the
        # preset of an ALREADY running beta weekend is re-applied on
        # the first tick after a restart (the season document carries
        # the name, the config object does not survive a restart).
        self._beta_applied: str | None = None

    # ------------------------------------------------------------------
    # Cycle switch + Lord's Day (§16, D1/D31)
    # ------------------------------------------------------------------
    async def run_cycle_switch(self, *, seed: int | None = None) -> dict[str, object]:
        """Run the Sunday 23:30 switch (D1) and the Lord's Day.

        Recharges every weekly budget, then draws ``lords_day_new_maps``
        non-out maps for Gaia. Raises SeasonExhaustedError (D31) when
        the pool cannot cover the draw - the season then ends
        automatically. Returns the cycle report for the announcement.
        """
        season = await self._require_season()
        # faux-depart-coherence-v2 (Drasah 03/12) : un switch de cycle ne
        # vit QUE sur une saison started — jamais en préparation (un
        # résidu de tirage Gaïa en setup empoisonnait le tirage initial
        # du prochain départ via la garde « territories exist »), ni
        # après le verdict.
        if str(getattr(season, "phase", "started")) != "started":
            logger.info(
                "kingdom: cycle switch refused — the season is %s, not started",
                getattr(season, "phase", ""),
            )
            return {
                "cycle": int(getattr(season, "current_cycle", 0) or 0),
                "skipped_not_started": True,
            }
        recharged = await self._attacks.recharge_weekly_budgets()
        season.current_cycle += 1
        await self._store.upsert_season(season.to_mongo())
        marriage_points = 0
        for kingdom in await self._kingdoms.kingdoms():
            if kingdom.is_gaia:
                continue
            # D59/D64: every Lord's Day the Chapelle grants marriage points.
            granted = self._config.parish.lords_day_points
            kingdom.marriage_points += granted
            marriage_points += granted
            await self._store.upsert_kingdom(kingdom.to_mongo())
        gaia = next((k for k in await self._kingdoms.kingdoms() if k.is_gaia), None)
        added: list[str] = []
        if gaia is not None and self._config.events.lords_day_new_maps > 0:
            added = await self._draw_gaia_maps(
                gaia.id, self._config.events.lords_day_new_maps, seed=seed
            )
        logger.info(
            "kingdom: cycle %s switched - %s budgets recharged, %s Gaia maps added",
            season.current_cycle,
            recharged,
            len(added),
        )
        alliances = False
        if self._diplomacy is not None:
            try:
                await self._diplomacy.recalculate()
                alliances = True
            except Exception:
                logger.warning("kingdom: alliance recomputation failed", exc_info=True)
        # cycles-sans-redraft-v1 (Drasah 25/10): the starter draft is
        # drawn ONCE at the season start — a cycle switch recalculates
        # the alliances but NEVER re-drafts. Civilizations afterwards
        # arrive only through play: cadastre conditions, marriages and
        # the Chef Mercenaire.
        return {
            "cycle": season.current_cycle,
            "recharged_budgets": recharged,
            "marriage_points": marriage_points,
            "gaia_new_maps": added,
            "gaia_kingdom_id": gaia.id if gaia is not None else None,
            "alliances_recomputed": alliances,
        }

    # ------------------------------------------------------------------
    # Age switch (§15, D18/D51)
    # ------------------------------------------------------------------
    async def run_age_switch(self) -> dict[str, object]:
        """Advance to the next age and distribute the epoch bonuses.

        Gaia's AI level follows the epoch scale (D18), each kingdom
        gains the epoch tech points, and the marriage capacity grows by
        the epoch's extra marriages (D53). The last age is a no-op.
        """
        season = await self._require_season()
        # faux-depart-coherence-v2 : même garde que le switch de cycle —
        # un âge n'avance jamais hors d'une saison started.
        if str(getattr(season, "phase", "started")) != "started":
            logger.info(
                "kingdom: age switch refused — the season is %s, not started",
                getattr(season, "phase", ""),
            )
            return {
                "age": str(getattr(season, "current_age_key", "")),
                "tech_points": 0,
                "extra_marriages": 0,
                "skipped_not_started": True,
            }
        keys = [age.key for age in self._config.ages]
        if season.current_age_key not in keys:
            raise ValueError(f"unknown age key in season: {season.current_age_key}")
        index = keys.index(season.current_age_key)
        if index + 1 >= len(keys):
            logger.info("kingdom: the season already sits in its last age")
            return {"age": season.current_age_key, "tech_points": 0, "extra_marriages": 0}
        epoch = self._config.ages[index + 1]
        season.current_age_key = epoch.key
        await self._store.upsert_season(season.to_mongo())
        for kingdom in await self._kingdoms.kingdoms():
            if kingdom.is_gaia:
                continue
            kingdom.tech_points_bank += epoch.tech_points
            kingdom.marriage_capacity += epoch.extra_marriages
            # D59: « +1 mariage » per epoch = a marriage point (currency).
            kingdom.marriage_points += epoch.extra_marriages
            await self._store.upsert_kingdom(kingdom.to_mongo())
        logger.info(
            "kingdom: age switched to %s (+%s tech, +%s marriages)",
            epoch.display_name,
            epoch.tech_points,
            epoch.extra_marriages,
        )
        return {
            "age": epoch.key,
            "display_name": epoch.display_name,
            "gaia_ai_level": epoch.gaia_ai_level,
            "tech_points": epoch.tech_points,
            "extra_marriages": epoch.extra_marriages,
        }

    async def rollback_age(self) -> dict[str, object]:
        """Undo the last age switch (Drasah's manual test seam).

        Moves the age pointer back one epoch and removes the bonuses
        the epoch granted (tech points, marriage capacity). Points
        already SPENT on technologies cannot be reclaimed — the bank
        simply floors at zero. The first age cannot be rolled back
        further (ValueError).
        """
        season = await self._require_season()
        keys = [age.key for age in self._config.ages]
        if season.current_age_key not in keys:
            raise ValueError(f"unknown age key in season: {season.current_age_key}")
        index = keys.index(season.current_age_key)
        if index == 0:
            raise ValueError("the season already sits in its first age")
        granted = self._config.ages[index]
        previous = self._config.ages[index - 1]
        season.current_age_key = previous.key
        await self._store.upsert_season(season.to_mongo())
        for kingdom in await self._kingdoms.kingdoms():
            if kingdom.is_gaia:
                continue
            kingdom.tech_points_bank = max(0, kingdom.tech_points_bank - granted.tech_points)
            kingdom.marriage_capacity = max(
                0, kingdom.marriage_capacity - granted.extra_marriages
            )
            kingdom.marriage_points = max(0, kingdom.marriage_points - granted.extra_marriages)
            await self._store.upsert_kingdom(kingdom.to_mongo())
        logger.info(
            "kingdom: age rolled back to %s (-%s tech, -%s marriages)",
            previous.display_name,
            granted.tech_points,
            granted.extra_marriages,
        )
        return {
            "age": previous.key,
            "display_name": previous.display_name,
            "tech_points": -granted.tech_points,
            "extra_marriages": -granted.extra_marriages,
        }

    # ------------------------------------------------------------------
    # Manual Lord's Day phase (Drasah's test seam, 2026-10-11)
    # ------------------------------------------------------------------
    async def enter_lords_day_phase(
        self, *, now: datetime | None = None, seed: int | None = None
    ) -> dict[str, object]:
        """Force the Lord's Day phase open and run its cycle switch.

        Drasah's manual test seam on the Paramètres panel: entering
        the phase runs the FULL Sunday switch (budgets recharged, Gaïa
        maps drawn, alliances recomputed) and forces the attack window
        open with the same shape as the real one (cycle slot → the
        next day at ``lords_day_end_hour``, 10.5h by default). The
        window stays open until ``exit_lords_day_phase`` closes it or
        the forced range ends on its own.
        """
        timestamp = now or game_now()
        report: dict[str, object] = dict(await self.run_cycle_switch(seed=seed))
        season = await self._require_season()
        duration = timedelta(days=1) - _cycle_slot_offset(self._config) + timedelta(
            hours=self._config.events.lords_day_end_hour
        )
        season.lords_day_forced_start = timestamp
        season.lords_day_forced_end = timestamp + duration
        await self._store.upsert_season(season.to_mongo())
        report["lords_day_forced"] = True
        report["lords_day_forced_until"] = season.lords_day_forced_end
        logger.info(
            "kingdom: manual Lord's Day phase opened until %s",
            season.lords_day_forced_end.isoformat(),
        )
        return report

    async def exit_lords_day_phase(self) -> None:
        """Close the manually forced Lord's Day window."""
        season = await self._require_season()
        season.lords_day_forced_start = None
        season.lords_day_forced_end = None
        await self._store.upsert_season(season.to_mongo())
        logger.info("kingdom: manual Lord's Day phase closed")

    async def end_season(self, *, force_tie: bool = False) -> dict[str, object]:
        """Apply the season-end verdict NOW (machine-temps-v3, admin seam).

        The time machine's « Fin de saison » button lands here: the
        public wrapper of the END slot's own closing pass (cancel the
        ongoing attacks, count the territories, crown the winner,
        phase ``ended``) — never a re-implementation. ``force_tie``
        closes the season ex aequo on the two leaders to rehearse
        the ShowMatch scenario (test workbench, Affaire 42).
        """
        season = await self._require_season()
        # faux-depart-coherence-v2 : le verdict ne tombe jamais hors
        # d'une saison started (une saison en préparation n'a rien à
        # juger, le panel a ses propres gardes pour l'admin).
        if str(getattr(season, "phase", "started")) != "started":
            logger.info(
                "kingdom: season end refused — the season is %s, not started",
                getattr(season, "phase", ""),
            )
            return {"skipped_not_started": True}
        return dict(await self._apply_season_end(force_tie=force_tie))

    # ------------------------------------------------------------------
    # Exploration (§17, D29/D30/D44)
    # ------------------------------------------------------------------
    async def run_exploration(
        self,
        ranking: list[str],
        *,
        seed: int | None = None,
    ) -> dict[str, object]:
        """Run the Saturday exploration FFA (optional, 1 lord/kingdom).

        ``ranking`` holds the kingdom ids best-first (the game result
        comes through the game contract, D20). Rewards: the first
        kingdom wins the drawn map as a territory plus one tech point,
        the second three, the third two, the others one; a tie at the
        top rewards both sides (D29); nobody leaves the map to Gaia
        and a single participant takes the lot unplayed (D30).
        """
        season = await self._require_season()
        drawn = await self._draw_free_map(seed=seed)
        # ffa-lots-v1 (Drasah 23/12) : le PALIER suit le nombre de
        # joueurs — 1-2 petit, 3-4 moyen, 5-7 grand ; les ⚙️ par rang.
        rewards: dict[str, int] = {}
        settings = self._config.events
        tier = ffa_reward_tier(settings, len(ranking))
        for kingdom_id in ranking:
            rewards[kingdom_id] = int(tier["other"][0])
        for index, key in enumerate(("first", "second", "third")):
            if len(ranking) > index:
                rewards[ranking[index]] = int(tier[key][0])
        winner_ids: list[str] = ranking[:1]
        if not ranking:
            # D30: no participant - the map goes to Gaia.
            gaia = next((k for k in await self._kingdoms.kingdoms() if k.is_gaia), None)
            if gaia is not None:
                await self._territories.draw_map_for(gaia.id, drawn)
                logger.info("kingdom: exploration unplayed - %s goes to Gaia", drawn)
            return {"map": drawn, "rewards": rewards, "winners": [gaia.id] if gaia else []}
        for kingdom_id in ranking:
            kingdom = await self._kingdom_by_id(kingdom_id)
            kingdom.tech_points_bank += rewards.get(kingdom_id, 0)
            await self._store.upsert_kingdom(kingdom.to_mongo())
        for kingdom_id in winner_ids:
            await self._territories.draw_map_for(kingdom_id, drawn)
        logger.info("kingdom: exploration on %s - rewards %s", drawn, rewards)
        return {"map": drawn, "rewards": rewards, "winners": winner_ids, "season_id": season.id}

    # ------------------------------------------------------------------
    # Restart-safe scheduling (D1)
    # ------------------------------------------------------------------
    async def run_due(
        self,
        now: datetime,
        *,
        snapshotter: Callable[[str], Awaitable[None]] | None = None,
    ) -> list[dict[str, object]]:
        """Replay every event slot missed since the season start (D1).

        The cadence is CALENDAR-based (Drasah's rule, 2026-10-11): the
        season launch IS cycle 1 (startcycle), the first Sunday 23:30
        switch moves to cycle 2, and the first Wednesday midnight
        switches the first age. A restart never skips a switch: this
        call walks the missed slots and replays them in chronological
        order (a cycle and an age are interleaved the way the calendar
        ordered them).

        Drasah's endcycle rule (2026-10-11): the cycle slots up to the
        last-but-one are NORMAL switches; the season's LAST Sunday slot
        is the END slot — no Lord's Day window opens, and the verdict
        applies at 23:59 (the slot plus 29 minutes): the ongoing
        attacks are cancelled, the closing counts the territories and
        the phase moves to ``ended``. Nothing replays afterwards.

        ``snapshotter`` (the time machine's hook, 2026-10-11): awaited
        with the slot kind right BEFORE each slot is applied — the
        caller photographs the exact pre-switch state, so the rewind
        can land on the exact moment a cycle or age switched.
        """
        season = await self._require_season()
        tz = _schedule_timezone(self._config)
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        if season.finished:
            return []
        # beta-weekend-v2: a restarted process re-applies the preset
        # of a STARTED beta (T0 reached) before replaying its slots —
        # an armed-not-started beta keeps the normal pace until T0.
        if season.beta_name and beta_started(season, now) and self._beta_applied != season.beta_name:
            apply_beta_preset(self._config, season.beta_name)
            self._beta_applied = season.beta_name
        due = self._due_slots(season, now, tz)
        reports: list[dict[str, object]] = []
        for _slot, kind in due:
            if snapshotter is not None:
                await snapshotter(kind)
            if kind == "end":
                report: dict[str, object] = dict(await self._apply_season_end())
            elif kind == "cycle":
                report = dict(await self.run_cycle_switch())
            else:
                report = dict(await self.run_age_switch())
            report["kind"] = kind
            reports.append(report)
            if kind == "end":
                break  # the season is over — nothing replays after the verdict
        return reports

    def _due_slots(
        self, season: SeasonState, now: datetime, tz: ZoneInfo
    ) -> list[tuple[datetime, str]]:
        """Return every due slot between the season start and ``now``.

        The cycle slots up to the last-but-one are normal switches;
        the LAST one is the END slot whose verdict applies at 23:59
        (the slot plus 29 minutes). The age slots after the last age
        are consumed silently — the last age switch is a no-op.

        beta-weekend-v1 (Drasah 17/10): when the season carries a
        beta slot plan, the crons are REPLACED by the explicit plan —
        one age slot, N cycle slots, one end slot at the official
        end moment (the LAST cycle is a NORMAL switch, the end is
        its own slot).
        """
        if season.beta_name:
            return self._beta_due_slots(season, now)
        cycle_slots = cron_slots_between(
            self._config.events.cycle_cron, season.started_at, now, tz
        )
        age_slots = cron_slots_between(
            self._config.events.age_cron, season.started_at, now, tz
        )
        keys = [age.key for age in self._config.ages]
        last_age = len(keys) - 1
        age_index = keys.index(season.current_age_key) if season.current_age_key in keys else None
        if age_index is None:
            logger.warning(
                "kingdom: unknown age key %r - age catch-up disabled",
                season.current_age_key,
            )
        due: list[tuple[datetime, str]] = []
        for index, slot in enumerate(cycle_slots):
            if index < season.current_cycle - 1:
                continue  # the switch already ran
            if index < self._config.weeks - 1:
                due.append((slot, "cycle"))
            else:
                # The end slot: the verdict applies at 23:59.
                end_at = slot + timedelta(minutes=29)
                if now >= end_at:
                    due.append((end_at, "end"))
        if age_index is not None and age_index < last_age:
            due.extend((slot, "age") for slot in age_slots[age_index:])
        due.sort(key=lambda item: item[0])
        return due

    def _beta_due_slots(
        self, season: SeasonState, now: datetime
    ) -> list[tuple[datetime, str]]:
        """Return the beta weekend's explicit plan: age, cycles, official end.

        Replay-safe like the cron path: an age slot is due once (the
        age index guard), a cycle slot ``index`` is due when
        ``current_cycle`` has not consumed it yet, and the end slot is
        due at the official end moment — ``run_due`` breaks right
        after it, so nothing replays past the verdict.
        """
        due: list[tuple[datetime, str]] = []
        keys = [age.key for age in self._config.ages]
        last_age = len(keys) - 1
        age_index = keys.index(season.current_age_key) if season.current_age_key in keys else None
        age_at = _utc(season.beta_age_at) if season.beta_age_at is not None else None
        if age_index is not None and age_index < last_age and age_at is not None and now >= age_at:
            due.append((age_at, "age"))
        for index, raw_slot in enumerate(season.beta_cycle_slots):
            if index < season.current_cycle - 1:
                continue  # the switch already ran
            slot = _utc(raw_slot)
            if now >= slot:
                due.append((slot, "cycle"))
        end_at = _utc(season.beta_end_at) if season.beta_end_at is not None else None
        if end_at is not None and now >= end_at:
            due.append((end_at, "end"))
        due.sort(key=lambda item: item[0])
        return due

    async def activate_beta(
        self,
        name: str,
        *,
        start_at: datetime,
        now: datetime | None = None,
    ) -> dict[str, object]:
        """Arm a beta weekend preset starting at the EXACT ``start_at``.

        The console interface (``lancer_beta now``, beta-weekend-v2,
        Drasah 17/10) captures the precise start — T0 — and lands
        here: the 52h plan (age T0+4h, cycles T0+10h/T0+34h, official
        end T0+52h) is computed FROM that moment and persisted on the
        season document. The compressed config applies AT T0, not at
        the arming: a beta armed for later leaves the season at its
        normal pace until the scheduler's first tick past T0. A start
        in the past is accepted as "starts now". Idempotent:
        re-arming recomputes the plan from the new start.
        """
        from botforge.mods.kingdom.beta_weekend import (
            apply_beta_preset,
            plan_beta_slots,
        )

        season = await self._require_season()
        if season.finished:
            raise ValueError("la saison est terminée — la beta se lance sur une saison en cours")
        # saison-mode-lock-v1 (Drasah 05/11): the format is frozen once
        # the season starts — a beta rides ONLY a fresh (setup) season.
        if str(getattr(season, "phase", "setup")) != "setup":
            raise BetaSeasonStartedError(
                "la saison est déjà démarrée — son format est figé ; "
                "pour changer de format il faut repartir du début de saison "
                "(mettre fin à la saison, puis relancer et re-choisir le format)"
            )
        timestamp = now or game_now()
        if start_at.tzinfo is None:
            start_at = start_at.replace(tzinfo=UTC)
        plan = plan_beta_slots(name, start_at)
        season.beta_name = name
        season.beta_start_at = plan["start_at"]
        season.beta_age_at = plan["age_at"]
        season.beta_cycle_slots = list(plan["cycle_slots"])
        season.beta_end_at = plan["end_at"]
        await self._store.upsert_season(season.to_mongo())
        # An immediate start applies the compressed config right away;
        # a future start waits for the first tick past T0.
        if plan["start_at"] <= timestamp:
            apply_beta_preset(self._config, name)
            self._beta_applied = name
        else:
            self._beta_applied = None
        return {
            "name": name,
            "start_at": plan["start_at"],
            "age_at": plan["age_at"],
            "cycle_slots": list(plan["cycle_slots"]),
            "end_at": plan["end_at"],
            "armed": plan["start_at"] > timestamp,
        }

    async def deactivate_beta(self) -> None:
        """Clear an armed/applied beta back to the classic format.

        depart-fourche-v1 (Drasah 22/11): the classic DEPARTURE owns the
        format — « 🎯 Démarrer la saison classique » wipes any beta a
        past drawer-toggle or dry-run armed before the season starts.
        Only legal while the season still sits in setup (mirrors the
        activation lock); everything passes through the usual
        upsert so a crash mid-way never leaves a half-armed doc.
        """
        from botforge.mods.kingdom.beta_weekend import restore_normal_config

        season = await self._require_season()
        if str(getattr(season, "phase", "setup")) != "setup":
            raise BetaSeasonStartedError(
                "la saison est déjà démarrée — son format est figé ; "
                "pour changer de format il faut finir la saison puis repartir"
            )
        if not season.beta_name:
            return  # nothing armed — the normal pace never left
        season.beta_name = None
        season.beta_start_at = None
        season.beta_age_at = None
        season.beta_cycle_slots = []
        season.beta_end_at = None
        await self._store.upsert_season(season.to_mongo())
        restore_normal_config(self._config)
        self._beta_applied = None

    async def _apply_season_end(self, *, force_tie: bool = False) -> dict[str, object]:
        """Apply the endcycle verdict at 23:59 (Drasah's end rule).

        Every ongoing attack is cancelled first, then the closing
        counts the territories (ShowMatch on a tie) and the phase moves
        to ``ended`` — the season stays frozen until the next launch.
        The season ALWAYS closes: a beta tie settles its ShowMatch by
        simulation right away (the verdict must land), while a classic
        tie leaves the ShowMatch pending outside the season (Affaire 42).
        """
        cancelled = await self._attacks.cancel_ongoing()
        season = await self._require_season()
        season.lords_day_forced_start = None
        season.lords_day_forced_end = None
        await self._store.upsert_season(season.to_mongo())
        from botforge.mods.kingdom.season_end import SeasonEndService

        closer = SeasonEndService(self._store, self._config, self._kingdoms, self._territories)
        report = dict(await closer.close_season(force_tie=force_tie))
        if report.get("showmatch") and season.beta_name:
            # Beta tie: the ShowMatch is simulated to completion and the
            # closing is replayed to land the verdict (idempotent).
            await closer.simulate_showmatch()
            report = dict(await closer.close_season())
            report["simulated_showmatch"] = True
        await self._kingdoms.set_phase("ended")
        report["cancelled_attacks"] = len(cancelled)
        report["phase"] = "ended"
        logger.info(
            "kingdom: season ended - %s ongoing attack(s) cancelled, winner %s",
            len(cancelled),
            report.get("winner_name"),
        )
        return report

    # ------------------------------------------------------------------
    # Public seams for the admin surfaces (Affaire 42 test workbench)
    # ------------------------------------------------------------------
    async def pending_showmatch(self) -> ShowMatchModel | None:
        """Return the last ShowMatch still unfinished, any season."""
        from botforge.mods.kingdom.season_end import SeasonEndService

        closer = SeasonEndService(self._store, self._config, self._kingdoms, self._territories)
        return await closer.pending_showmatch()

    async def simulate_next_duel(self, *, seed: int | None = None) -> ShowMatchModel:
        """Prepare and decide a single pending ShowMatch duel at random."""
        from botforge.mods.kingdom.season_end import SeasonEndService

        closer = SeasonEndService(self._store, self._config, self._kingdoms, self._territories)
        return await closer.simulate_next_duel(seed=seed)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
def ffa_reward_tier(settings: Any, count: int) -> dict[str, tuple[int, int]]:
    """Le palier du lot selon le nombre de joueurs (ffa-lots-v1,
    Drasah 23/12) — petit (1-2), moyen (3-4), grand (5-7)."""
    if count <= 2:
        tier = getattr(settings, "ffa_rewards_small", None)
    elif count <= 4:
        tier = getattr(settings, "ffa_rewards_medium", None)
    else:
        tier = getattr(settings, "ffa_rewards_large", None)
    if not tier:
        tier = {"first": (2, 2), "second": (1, 2), "third": (0, 0), "other": (0, 0)}
    return {
        "first": tuple(tier.get("first", (2, 2))),
        "second": tuple(tier.get("second", (1, 2))),
        "third": tuple(tier.get("third", (0, 0))),
        "other": tuple(tier.get("other", (0, 0))),
    }


    async def _draw_free_map(self, *, seed: int | None = None) -> str:
        """Draw one allowed map that is not out yet (§17).

        taverne-alcool-v1 (Drasah 23/12) : la PILE sert l'Expédition —
        à son tirage, LA DERNIÈRE carte bue GLOBALEMENT (le dessus le
        plus frais parmi toutes les piles) remplace le hasard ; une
        fois la map révélée, elle est GRAVÉE — plus rien ne la change.
        Les cartes périmées sont écartées en silence."""
        out = await self._territories.drawn_map_keys()
        catalog = [entry.key for entry in self._config.maps]
        pool = [key for key in catalog if key not in out]
        if not pool:
            raise MapPoolExhaustedError("no allowed map remains to draw", missing=1)
        try:
            kingdoms = sorted(
                [
                    k
                    for k in await self._kingdoms.kingdoms()
                    if getattr(k, "map_deck", None)
                ],
                key=lambda k: int(getattr(k, "map_deck_last_push", 0) or 0),
                reverse=True,
            )
            while kingdoms:
                kingdom = kingdoms.pop(0)
                deck = [str(item) for item in (kingdom.map_deck or [])]
                while deck:
                    top = deck.pop()
                    if top in pool:
                        kingdom.map_deck = deck
                        await self._store.upsert_kingdom(kingdom.to_mongo())
                        logger.info(
                            "kingdom: la map de l'Expédition vient de la pile de %s (%s)",
                            kingdom.id,
                            top,
                        )
                        return top
                kingdom.map_deck = []
                await self._store.upsert_kingdom(kingdom.to_mongo())
        except Exception:  # noqa: BLE001 — le hasard reste la roue de secours
            logger.warning("kingdom: the piles read failed at the FFA draw", exc_info=True)
        rng = random.Random(seed)  # noqa: S311 - game draw, not crypto
        return rng.choice(pool)

    async def _draw_gaia_maps(
        self, gaia_id: str, count: int, *, seed: int | None = None
    ) -> list[str]:
        """Draw ``count`` non-out maps as Gaia territories (§16, D31)."""
        out = await self._territories.drawn_map_keys()
        catalog = [entry.key for entry in self._config.maps]
        pool = [key for key in catalog if key not in out]
        if len(pool) < count:
            raise SeasonExhaustedError(
                "Gaia cannot receive the Lord's Day maps - the season ends",
                missing=count - len(pool),
            )
        rng = random.Random(seed)  # noqa: S311 - game draw, not crypto
        rng.shuffle(pool)
        for key in pool[:count]:
            await self._territories.draw_map_for(gaia_id, key)
        return pool[:count]

    async def _kingdom_by_id(self, kingdom_id: str) -> KingdomModel:
        """Resolve a kingdom by id."""
        kingdom = next(
            (item for item in await self._kingdoms.kingdoms() if item.id == kingdom_id),
            None,
        )
        if kingdom is None:
            raise ValueError(f"no kingdom with this id: {kingdom_id}")
        return kingdom

    async def _require_season(self) -> SeasonState:
        """Return the running season or raise the no-season error."""
        season = await self._kingdoms.current_season()
        if season is None:
            from botforge.mods.kingdom.service import NoSeasonError

            raise NoSeasonError("no season is running")
        return season
