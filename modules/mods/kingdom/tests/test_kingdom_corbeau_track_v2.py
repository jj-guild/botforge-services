"""corbeau-track-v2 (Drasah 28/11) — le suivi Corbeau version 2.

Les règles verrouillées (chacune = un test) :
- bêta : la fenêtre de suivi ET le retour du corbeau = 20 minutes
  (BETA_TRACK_SECONDS) — tout le reste de la volière reste à 5 min ;
- le royaume traceur CONNAÎT sa fenêtre (seam trackers_of_lord /
  tracked_by), le suivi ne la connaît jamais ;
- seul le royaume VISÉ et traceur voit l'ordre réel du draft ;
- l'écran d'information du suivi est une surface déclarée, avec son
  bouton Continuer — rien d'engagé, unique indicateur de statut.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import discord
import pytest

import botforge.mods.kingdom.cogs.kingdom.voliere as voliere_cog
import botforge.mods.kingdom.voliere as voliere_engine
from botforge.mods.kingdom.models import KingdomModel, KingdomType

_NOW = datetime(2026, 11, 28, 12, 0, 0, tzinfo=UTC)


class _Store:
    async def upsert_kingdom(self, doc: Any) -> None:
        return None


def async_lambda(value: Any):
    async def _call() -> Any:
        return value

    return _call


def _kingdom(name: str, bank: int = 0) -> KingdomModel:
    return KingdomModel(
        id=f"id-{name}",
        season_id="season-1",
        name=name,
        type=KingdomType.PLAYER,
        tech_points_bank=bank,
        voliere_slots=["corbeau"],
    )


def _lord(lord_id: str, kingdom_id: str) -> SimpleNamespace:
    return SimpleNamespace(
        id=lord_id, kingdom_id=kingdom_id, left=False, display_name=lord_id
    )


def _service(
    kingdoms: list[KingdomModel], lords: list[Any], *, beta: bool = True
) -> voliere_engine.VoliereService:
    season = SimpleNamespace(
        current_age_key="feudal_age",
        beta_name="Beta Test" if beta else None,
        beta_start_at=None,  # armed legacy v1 → started
    )
    stack_kingdoms = SimpleNamespace(
        kingdoms=async_lambda(kingdoms),
        lords=async_lambda(lords),
        current_season=async_lambda(season),
    )
    config = SimpleNamespace(
        ages=[SimpleNamespace(key="feudal_age")],
        voliere=SimpleNamespace(
            corbeau_civ_cooldown_hours=72,
            corbeau_verify_cooldown_hours=24,
            corbeau_track_cooldown_hours=48,
            corbeau_track_window_hours=24,
            corbeau_theft_delay_hours=1,
            corbeau_theft_contest_minutes=5,
            faucon_territory_cooldown_hours=96,
            faucon_sabotage_cooldown_hours=48,
            faucon_release_cooldown_hours=168,
            faucon_release_window_hours=24,
            pigeon_civ_cooldown_hours=72,
            pigeon_question_cooldown_hours=1,
            pigeon_dm_cooldown_hours=1,
        ),
    )
    return voliere_engine.VoliereService(
        _Store(), config, stack_kingdoms, object(), object()
    )


@pytest.mark.asyncio
async def test_the_beta_tracking_lands_in_twenty_minutes() -> None:
    """bêta : la fenêtre de suivi ET le retour du corbeau = 20 minutes —
    tout le reste de la volière reste à 5 minutes (Drasah 28/11)."""
    francs = _kingdom("Francs")
    omeyyades = _kingdom("Omeyyades")
    victim = _lord("lord-victim", "id-Omeyyades")
    service = _service([francs, omeyyades], [victim], beta=True)
    assert service._cooldown_seconds("corbeau_track", True) == 20 * 60
    assert service._cooldown_seconds("corbeau_civ", True) == 5 * 60, "the rest stays at 5"
    assert service._cooldown_seconds("corbeau_track", False) == 48 * 3600
    until = await service.track_lord("id-Francs", "lord-victim", now=_NOW)
    assert int(until) - int(_NOW.timestamp()) == 20 * 60, "the beta window is 20 min"
    refreshed = next(k for k in await service._kingdoms.kingdoms() if str(k.id) == "id-Francs")
    assert (
        int((refreshed.voliere_cooldowns or {}).get("corbeau", 0)) - int(_NOW.timestamp())
        == 20 * 60
    ), "the corbeau returns 20 min later in beta"


@pytest.mark.asyncio
async def test_the_real_season_window_stays_at_24_hours() -> None:
    francs = _kingdom("Francs")
    omeyyades = _kingdom("Omeyyades")
    victim = _lord("lord-victim", "id-Omeyyades")
    service = _service([francs, omeyyades], [victim], beta=False)
    until = await service.track_lord("id-Francs", "lord-victim", now=_NOW)
    assert int(until) - int(_NOW.timestamp()) == 24 * 3600


@pytest.mark.asyncio
async def test_trackers_of_lord_exposes_the_tracker_never_the_secret() -> None:
    """Le seam des traceurs : kingdom_id + kingdom_name + until — la
    fenêtre du traceur, jamais lisible par le suivi lui-même."""
    francs = _kingdom("Francs")
    omeyyades = _kingdom("Omeyyades")
    byzantins = _kingdom("Byzantins")
    victim = _lord("lord-victim", "id-Omeyyades")
    service = _service([francs, omeyyades, byzantins], [victim], beta=True)
    until = await service.track_lord("id-Francs", "lord-victim", now=_NOW)
    trackers = await service.trackers_of_lord("lord-victim", now=_NOW)
    assert [t["kingdom_name"] for t in trackers] == ["Francs"]
    assert trackers[0]["kingdom_id"] == "id-Francs"
    assert int(trackers[0]["until"]) == int(until)
    assert await service.lord_tracked("lord-victim", now=_NOW) is True
    assert await service.tracked_by("id-Francs", "lord-victim", now=_NOW) is True
    assert await service.tracked_by("id-Byzantins", "lord-victim", now=_NOW) is False
    # the window closes — nobody tracks him anymore
    later = _NOW + timedelta(minutes=21)
    assert await service.trackers_of_lord("lord-victim", now=later) == []
    assert await service.lord_tracked("lord-victim", now=later) is False
    assert await service.tracked_by("id-Francs", "lord-victim", now=later) is False


@pytest.mark.asyncio
async def test_only_the_tracking_defender_sees_the_real_order() -> None:
    """corbeau-track-v2 : seul le royaume VISÉ dont le corbeau suit
    l'attaquant voit l'ordre réel — le gate pickban lit le seam."""

    class _VoliereStub:
        def __init__(self, answer: bool) -> None:
            self.answer = answer

        async def tracked_by(self, kingdom_id: str, lord_id: str, *, now: Any) -> bool:
            self.seen = (kingdom_id, lord_id)
            return self.answer

    attack = SimpleNamespace(
        defender_kingdom_id="id-Francs", attacker_lord_id="lord-victim"
    )
    stack = SimpleNamespace(voliere=_VoliereStub(True))
    assert await voliere_cog.defender_sees_real_order(stack, attack) is True
    assert stack.voliere.seen == ("id-Francs", "lord-victim")
    stack_no = SimpleNamespace(voliere=_VoliereStub(False))
    assert await voliere_cog.defender_sees_real_order(stack_no, attack) is False
    # no engine, no gate — the seeded shuffle stays
    assert await voliere_cog.defender_sees_real_order(SimpleNamespace(voliere=None), attack) is False


def test_the_tracked_warning_screen_is_declared_and_informative() -> None:
    """L'écran du suivi : surface déclarée, bouton Continuer, rien
    d'engagé — il ne dit NI qui observe, NI jusqu'à quand."""
    from botforge.discord.ui.view_footer import require_declared_view_id

    require_declared_view_id("panel:mod:kingdom:corbeau:tracked")
    view = voliere_cog.tracked_warning_view("fr")
    items = list(view.walk_children())  # type: ignore[attr-defined]
    ids = [str(item.custom_id) for item in items if getattr(item, "custom_id", None)]
    assert "kingdom:corbeau:tracked:continue" in ids, "the Continuer rides the screen"
    body = "".join(str(getattr(item, "content", "") or "") for item in items)
    assert "corbeau" in body.lower()
    # the view id footer carries the platform's last-render date (#467) -
    # the NO-timestamp rule covers the screen's own content, never the
    # footer item (a "-#" line)
    content_only = "".join(
        str(getattr(item, "content", "") or "")
        for item in items
        if not str(getattr(item, "content", "") or "").lstrip().startswith("-#")
    )
    assert "<t:" not in content_only, "the tracked lord NEVER sees the window's end"


def test_the_track_v2_strings_exist_in_both_locales() -> None:
    fr = voliere_cog._STRINGS["fr"]
    en = voliere_cog._STRINGS["en"]
    assert set(fr.keys()) == set(en.keys()), "both locales carry the SAME keys"
    for key in (
        "track_announce",
        "track_done",
        "tracked_warning_title",
        "tracked_warning_body",
        "tracked_continue_button",
        "feed_attack",
        "feed_defense",
        "feed_plan",
        "feed_market",
    ):
        assert str(fr[key]), f"the key {key} must not be empty (fr)"
        assert str(en[key]), f"the key {key} must not be empty (en)"
    # the announce carries the live timer — the tracker KNOWS his window
    assert "<t:{ts}:R>" in fr["track_announce"]
    # the feed carries the full detail (seigneur + carte + royaume visé)
    assert "{name}" in fr["feed_attack"] and "{map}" in fr["feed_attack"]
    assert "{target}" in fr["feed_attack"]
    # the tracked lord's warning NEVER carries a timestamp
    assert "<t:" not in fr["tracked_warning_body"]


def test_the_tracked_continue_button_is_registered_restart_proof() -> None:
    """The warning screen's Continuer is a restart-proof DynamicItem."""
    import re

    from botforge.mods.kingdom.cogs.kingdom.panel import TrackedContinueButton

    assert re.match(TrackedContinueButton.template, "kingdom:corbeau:tracked:continue")


def test_the_real_order_marker_exists_in_the_pickban_catalog() -> None:
    """Le marqueur « ordre réel » vit dans le catalogue du pick & ban
    (la surface qui le rend)."""
    from botforge.mods.kingdom.cogs.kingdom.strings import strings as _cat

    assert "ordre réel" in str(_cat("fr")["tracked_order_note"]).lower()
    assert "real order" in str(_cat("en")["tracked_order_note"]).lower()


@pytest.mark.asyncio
async def test_the_tracking_itinerary_extra_is_additive() -> None:
    """corbeau-track-v2 (Drasah 29/11) : l'effet du suivi est ADDITIF —
    +4 h en saison classique (DONNÉE de conf, jamais le remplacement
    24 h de voliere-v1), +5 minutes sous une bêta armée."""
    import botforge.mods.kingdom.attacks as attacks_engine

    def _stack(beta: bool) -> Any:
        season = SimpleNamespace(
            beta_name="Beta Test" if beta else None,
            beta_start_at=None,  # armed legacy v1 → started
        )
        return SimpleNamespace(
            _config=SimpleNamespace(
                voliere=SimpleNamespace(corbeau_track_itinerary_extra_hours=4)
            ),
            _kingdoms=SimpleNamespace(current_season=async_lambda(season)),
        )

    classic = await attacks_engine.AttacksService._corbeau_track_extra_minutes(
        _stack(False), _NOW
    )
    assert classic == 4 * 60, "classic: the itinerary gains +4 ADDITIVE hours"
    beta = await attacks_engine.AttacksService._corbeau_track_extra_minutes(
        _stack(True), _NOW
    )
    assert beta == 5, "beta: the itinerary gains +5 ADDITIVE minutes"
    # the flat 24h REPLACEMENT of voliere-v1 is gone, everywhere
    import inspect

    assert "CORBEAU_TRACK_DELAY_MINUTES" not in inspect.getsource(attacks_engine), (
        "the 24h flat replacement must stay dead"
    )


@pytest.mark.asyncio
async def test_the_declaration_never_feeds_a_defense() -> None:
    """corbeau-track-fix (Drasah 29/11) : une déclaration d'attaque
    N'EST PAS une défense — le feed « défense » ne peut partir QUE
    du clic Défendre du seigneur qui agit réellement."""
    import inspect

    from botforge.mods.kingdom.cogs.kingdom import panel as _panel

    declare_src = inspect.getsource(_panel._corbeau_declare_feed)
    assert "feed_defense" not in declare_src, (
        "a declaration must NEVER announce a defense"
    )
    assert "feed_attack" in declare_src, "the declaration still feeds the attacker"
    defense_src = inspect.getsource(_panel._corbeau_defense_feed)
    assert "feed_defense" in defense_src, "the defense feed rides the defense click"
    defend_src = inspect.getsource(_panel.DefendButton.callback)
    assert "_corbeau_defense_feed" in defend_src, (
        "the DefendButton feeds the trackers of the REAL defender"
    )


@pytest.mark.asyncio
async def test_the_tracking_attacker_sees_the_real_order_too() -> None:
    """corbeau-track-symetrie (Drasah 29/11) : la mécanique « ordre
    réel » est SYMÉTRIQUE — l'attaquant dont le corbeau suit le
    défenseur voit l'ordre réel du draft du défenseur (jamais quand
    l'IA prend la défense : on ne trace pas un bot)."""
    class _VoliereStub:
        def __init__(self) -> None:
            self.seen: list[tuple[str, str]] = []

        async def tracked_by(self, kingdom_id: str, lord_id: str, *, now: Any) -> bool:
            self.seen.append((kingdom_id, lord_id))
            return kingdom_id == "id-Francs" and lord_id == "lord-blank"

    attack = SimpleNamespace(
        attacker_kingdom_id="id-Francs",
        attacker_lord_id="lord-drasah",
        defender_kingdom_id="id-Omeyyades",
        defender_lord_id="lord-blank",
        ai_defender=False,
    )
    stack = SimpleNamespace(voliere=_VoliereStub())
    assert await voliere_cog.attacker_sees_real_order(stack, attack) is True
    assert stack.voliere.seen == [("id-Francs", "lord-blank")], (
        "the gate reads the ATTACKER kingdom tracking the DEFENDER lord"
    )
    # the AI defense is never tracked — nobody clicked, nobody is followed
    ai_attack = SimpleNamespace(**{**attack.__dict__, "ai_defender": True})
    assert await voliere_cog.attacker_sees_real_order(stack, ai_attack) is False
    # no engine, no gate
    assert await voliere_cog.attacker_sees_real_order(
        SimpleNamespace(voliere=None), attack
    ) is False
    # the pickban gate covers BOTH sides (the attacker side rides it too)
    import inspect

    from botforge.mods.kingdom.cogs.kingdom import pickban as _pickban

    payload_src = inspect.getsource(_pickban.sabotage_reveal_payload)
    assert "_side_sees_real_order" in payload_src, (
        "the reveal payload gates BOTH directions with the SAME seam"
    )
    assert 'side == "defender" and' not in payload_src, (
        "the defender-only shortcut must be gone"
    )
