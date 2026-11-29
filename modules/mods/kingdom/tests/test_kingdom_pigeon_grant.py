"""pigeon-civ-v1 (Drasah 29/11) — la civ du Pigeon est une acquisition
TEMPORAIRE à maintenance par timer.

Les règles verrouillées (chacune = un test) :
- provenance 🕊️ : « pigeon » est une origine officielle du registre
  (badge 🕊️ dans Alliance, Priorité 👑 > 💍 > 🗺️ > 🕊️) ;
- le tirage gratifie la civ de 5 jours (temps de jeu, DONNÉE de conf),
  1 jour sous une bêta armée ;
- la civ reste en main tant que le grant vit, tombe au premier passage
  de cycle qui voit le grant échu (une civ sans maintenance = chute) ;
- la vue ⏳ Durées dit COMMENT chaque civ expire (timer, mariage,
  condition, prochain cycle).
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

import botforge.mods.kingdom.cogs.kingdom.realm_content as realm_content_cog
import botforge.mods.kingdom.diplomacy as diplomacy_engine
import botforge.mods.kingdom.voliere as voliere_engine
from botforge.mods.kingdom.models import (
    CIV_ACQUISITION_ORIGINS,
    KingdomModel,
    KingdomType,
)

_NOW = datetime(2026, 11, 29, 12, 0, 0, tzinfo=UTC)


class _Store:
    def __init__(self) -> None:
        self.saved: list[Any] = []

    async def upsert_kingdom(self, doc: Any) -> None:
        self.saved.append(doc)


def async_lambda(value: Any):
    async def _call() -> Any:
        return value

    return _call


def _kingdom(name: str, civs: list[str]) -> KingdomModel:
    return KingdomModel(
        id=f"id-{name}",
        season_id="season-1",
        name=name,
        type=KingdomType.PLAYER,
        tech_points_bank=0,
        voliere_slots=["pigeon"],
        civilizations=list(civs),
    )


def _voliere_service(
    kingdoms: list[KingdomModel], lords: list[Any], *, beta: bool
) -> voliere_engine.VoliereService:
    season = SimpleNamespace(
        current_age_key="feudal_age",
        beta_name="Beta Test" if beta else None,
        beta_start_at=None,
    )
    stack_kingdoms = SimpleNamespace(
        kingdoms=async_lambda(kingdoms),
        lords=async_lambda(lords),
        current_season=async_lambda(season),
    )
    config = SimpleNamespace(
        ages=[SimpleNamespace(key="feudal_age")],
        civilizations=[SimpleNamespace(key=key) for key in ("tupi", "slave", "francs")],
        voliere=SimpleNamespace(
            pigeon_civ_keep_days=5,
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
            pigeon_civ_cooldown_hours=1,
            pigeon_question_cooldown_hours=1,
            pigeon_dm_cooldown_hours=1,
        ),
    )
    return voliere_engine.VoliereService(_Store(), config, stack_kingdoms, object(), object())


def test_pigeon_is_a_first_class_acquisition_origin() -> None:
    """« pigeon » vit dans le registre des origines, avec sa badge 🕊️."""
    assert "pigeon" in CIV_ACQUISITION_ORIGINS
    assert realm_content_cog._ORIGIN_EMOJI["pigeon"] == "🕊️"
    kingdom = _kingdom("Aegis", [])
    kingdom.record_acquisition("tupi", "pigeon", int(_NOW.timestamp()))
    assert kingdom.civilization_acquisitions["tupi"]["origin"] == "pigeon"


@pytest.mark.asyncio
async def test_the_draw_hides_the_civ_until_the_pigeon_returns() -> None:
    """pigeon-reveal-v1 (design verrouillé Drasah 29/11) : le tirage
    N'EST PAS le gain — la civ voyagé CACHÉE : ni la main, ni le
    grant, ni le registre ne bougent au clic ; seul le vol part."""
    lords = [SimpleNamespace(id="l1", married_civilization=None, left=False)]
    kingdom = _kingdom("Aegis", ["francs"])
    service = _voliere_service([kingdom], lords, beta=True)
    drawn, return_ts = await service.pick_civilization(
        "id-Aegis", "pigeon_civ", now=_NOW
    )
    assert drawn in ("tupi", "slave"), "the draw avoids the hand"
    assert drawn in (kingdom.voliere_pending or {}), "the civ rides the flight"
    assert drawn not in kingdom.civilizations, "the hand does NOT change at the click"
    assert kingdom.voliere_grants == {}, "no grant before the return"
    assert kingdom.civilization_acquisitions == {}, "no acquisition before the return"
    assert int(return_ts) > int(_NOW.timestamp()), "the note carries the return stamp"


@pytest.mark.asyncio
async def test_the_return_reveals_grants_and_records() -> None:
    """Au RETOUR du Pigeon : reveal — la civ rejoint la main, le grant
    démarre AU RETOUR (5 j classique / 1 j bêta), l'acquisition 🕊️
    part de la date du retour, et le royaume touché est retourné."""
    lords = [SimpleNamespace(id="l1", married_civilization=None, left=False)]
    for beta, days in ((False, 5), (True, 1)):
        kingdom = _kingdom("Aegis", ["francs"])
        service = _voliere_service([kingdom], lords, beta=beta)
        drawn, return_ts = await service.pick_civilization(
            "id-Aegis", "pigeon_civ", now=_NOW
        )
        back_at = datetime.fromtimestamp(int(return_ts), tz=UTC)
        # avant le retour : le balayage ne révèle RIEN
        early = await service.resolve_pigeon_returns(now=back_at - timedelta(seconds=1))
        assert early == [], "nothing lands before the pigeon returns"
        assert drawn not in kingdom.civilizations
        touched = await service.resolve_pigeon_returns(now=back_at)
        assert touched == ["id-Aegis"], "the reveal touches the kingdom"
        assert drawn in kingdom.civilizations, "the reveal joins the hand"
        assert kingdom.voliere_pending == {}, "the flight is consumed"
        assert int(kingdom.voliere_grants[drawn]) == int(return_ts) + days * 86400
        assert kingdom.civilization_acquisitions[drawn]["origin"] == "pigeon"
        assert int(kingdom.civilization_acquisitions[drawn]["at"]) == int(return_ts)


def _diplomacy_service() -> diplomacy_engine.DiplomacyService:
    config = SimpleNamespace(civilizations=())
    return diplomacy_engine.DiplomacyService(
        _Store(), config, SimpleNamespace(), SimpleNamespace()
    )


@pytest.mark.asyncio
async def test_a_living_grant_maintains_an_expired_one_drops() -> None:
    """La maintenance : le grant vivant GARDE la civ au passage de
    cycle, le grant échu la laisse tomber (sans maintenance = chute)."""
    service = _diplomacy_service()
    now_ts = int(time.time())
    living = SimpleNamespace(voliere_grants={"tupi": now_ts + 3600})
    dead = SimpleNamespace(voliere_grants={"slave": now_ts - 3600})
    assert await service._live_hand(living, [], [], 0) == ["tupi"], (
        "a living grant keeps the drawn civ in hand"
    )
    assert await service._live_hand(dead, [], [], 0) == [], (
        "an expired grant drops: no maintenance, no civ"
    )


def test_the_pigeon_badge_loses_to_every_stronger_source() -> None:
    """Le ladder de provenance : 👑 > 💍 > 🗺️ > 🕊️."""
    service = _diplomacy_service()
    granted = {"tupi"}
    assert (
        service._live_origin("tupi", set(), [], [], granted) == "pigeon"
    ), "a granted-only civ wears the 🕊️"
    assert (
        service._live_origin("tupi", set(), ["tupi"], [], granted) == "marriage"
    ), "a marriage is stronger than the Pigeon"
    assert (
        service._live_origin("tupi", set(), [], ["tupi"], granted) == "condition"
    ), "a cadastre condition is stronger than the Pigeon"
    assert service._live_origin("tupi", {"tupi"}, [], [], granted) == "royal"


@pytest.mark.asyncio
async def test_the_durations_window_tells_how_each_civ_expires() -> None:
    """⏳ Durées : la civ du Pigeon porte sa date d'expiration, les
    autres leur mode de chute (mariage, condition, prochain cycle)."""
    now_ts = int(time.time())
    kingdom = SimpleNamespace(
        name="Aegis",
        civilizations=["tupi", "francs"],
        voliere_grants={"tupi": now_ts + 3600},
        civilization_acquisitions={
            "tupi": {"origin": "pigeon", "at": now_ts},
            "francs": {"origin": "starter", "at": now_ts},
        },
    )
    stack = SimpleNamespace(
        config=SimpleNamespace(
            civilizations=[
                SimpleNamespace(key="tupi", display_name="Tupi"),
                SimpleNamespace(key="francs", display_name="Francs"),
            ]
        )
    )
    for locale in ("fr", "en"):
        strings = realm_content_cog._CONTENT_STRINGS[locale]
        for key in (
            "alliances_durations_expires",
            "alliances_durations_until_marriage",
            "alliances_durations_while_condition",
            "alliances_durations_next_cycle",
        ):
            assert str(strings[key]), f"{key} must not be empty ({locale})"
        window = await realm_content_cog._window_durations(strings, kingdom, stack)
        assert "expire le" in window or "expires on" in window, (
            "the pigeon civ shows its timer"
        )
        assert "prochain cycle" in window or "next cycle" in window, (
            "the un-maintained starter shows its fall"
        )


@pytest.mark.asyncio
async def test_an_expired_grant_drops_mid_cycle_at_its_own_timer() -> None:
    """pigeon-civ-v1 (Drasah 29/11) : le timer du Pigeon NE SUIT PAS le
    cycle — un grant échu fait tomber sa civ à SA date (passe de 5 min),
    sauf si une maintenance plus forte (mariage) la tient."""
    kingdom = _kingdom("Aegis", ["tupi", "slave"])
    now_ts = int(time.time())
    kingdom.voliere_grants = {
        "tupi": now_ts - 10,   # échu, sans autre maintien → chute
        "slave": now_ts - 10,   # échu mais MARIÉE → elle tient
    }
    married = SimpleNamespace(
        id="l-married", kingdom_id="id-Aegis", left=False,
        married_civilization="slave", royal_marriage=False,
    )
    kingdoms_service = SimpleNamespace(
        kingdoms=async_lambda([kingdom]),
        lords=async_lambda([married]),
    )
    territories = SimpleNamespace(territories=async_lambda([]))
    service = diplomacy_engine.DiplomacyService(
        _Store(), SimpleNamespace(civilizations=()), kingdoms_service, territories
    )
    touched = await service.expire_pigeon_grants()
    assert touched == ["id-Aegis"], "the touched kingdom rides back to the refresh"
    assert "tupi" not in kingdom.civilizations, "an un-maintained expired civ falls"
    assert "slave" in kingdom.civilizations, "a married civ survives its timer"
    assert kingdom.voliere_grants == {}, "dead grants are pruned"
    # a living grant is left alone
    kingdom.voliere_grants = {"francs": now_ts + 3600}
    assert await service.expire_pigeon_grants() == []
    assert kingdom.voliere_grants == {"francs": now_ts + 3600}


def test_the_signature_carries_the_grants_and_the_mercenary_block() -> None:
    """La garde du panneau : grants Pigeon + bloc mercenaire font partie
    de la matière — un changement de l'un RE-rend le panneau."""
    now_ts = int(time.time())
    base = SimpleNamespace(
        name="Aegis", civilizations=["tupi"], civilization_acquisitions={},
        voliere_grants={"tupi": now_ts + 3600},
    )
    sig = realm_content_cog._alliance_signature(base, "fr", "l1:slave:2")
    changed_grant = realm_content_cog._alliance_signature(base, "fr", "l1:slave:2")
    assert sig == changed_grant
    base.voliere_grants = {"tupi": now_ts + 7200}
    assert realm_content_cog._alliance_signature(base, "fr", "l1:slave:2") != sig, (
        "a grant change re-renders the panel"
    )
    assert realm_content_cog._alliance_signature(base, "fr", "l1:slave:1") != sig, (
        "a mercenary use spent re-renders the panel"
    )


def test_the_panel_legend_replaces_the_hand_text() -> None:
    """Les images SONT la main — le texte répétitif disparaît, la
    légende des badges (perdue au portage) revient, avec le 🕊️."""
    fr = realm_content_cog._CONTENT_STRINGS["fr"]
    en = realm_content_cog._CONTENT_STRINGS["en"]
    assert "🕊️" in fr["alliances_panel_legend"]
    assert "🕊️" in en["alliances_panel_legend"]
    import inspect

    body_src = inspect.getsource(realm_content_cog._alliances_body)
    assert "alliances_panel_legend" in body_src, "the body wears the legend"
    assert "strings[\"alliances_panel_hand\"]" not in body_src, (
        "the repetitive hand text line is gone from the body"
    )


@pytest.mark.asyncio
async def test_the_scriptorium_mention_rides_the_stored_id_seam(monkeypatch) -> None:
    """scriptorium-mention-v1 : la mention se résout par l'ID STOCKÉ
    (une entrée PAR GUILDE — chaque Discord résout son salon
    automatiquement), le nom n'est qu'un repli."""
    import botforge.discord.ui.panels_provisioning as provisioning

    async def _stored(guild_id: str, scope: str, key: str):
        assert (scope, key) == ("mod/kingdom", "scriptorium")
        return "1574732681852485803" if guild_id == "g1" else None

    monkeypatch.setattr(provisioning, "stored_channel_id", _stored)
    no_name_guild = SimpleNamespace(id="g1", channels=[])
    named_guild = SimpleNamespace(
        id="g2",
        channels=[SimpleNamespace(name="📜・scriptorium", id="42")],
    )
    empty_guild = SimpleNamespace(id="g3", channels=[])
    assert await realm_content_cog._scriptorium_mention(no_name_guild) == (
        "<#1574732681852485803>"
    ), "the stored id wins without any name lookup"
    assert await realm_content_cog._scriptorium_mention(named_guild) == "<#42>", (
        "the decoded name remains the fallback when nothing is stored"
    )
    assert await realm_content_cog._scriptorium_mention(empty_guild) == ""


@pytest.mark.asyncio
async def test_the_next_cycle_window_reads_the_engine_projection() -> None:
    """prochain-cycle-v1 : la fenêtre 🔭 lit la VRAIE projection du
    moteur (kept/arriving/dropping) — jamais la liste brute du
    dernier passage, et jamais une fenêtre qui n'annonce rien."""
    fr = realm_content_cog._CONTENT_STRINGS["fr"]

    class _Diplo:
        async def alliance_projection(self, kingdom_id: str):
            assert kingdom_id == "id-Aegis"
            return {
                "kept": ["maya"],
                "arriving": ["tupi"],
                "dropping": ["slave"],
                "near_unlocks": [{"civ": "francs", "hint": "+1 map: acropolis"}],
            }

    stack = SimpleNamespace(diplomacy=_Diplo(), config=SimpleNamespace(civilizations=[]))
    kingdom = SimpleNamespace(id="id-Aegis", name="Aegis", civilizations=["maya", "slave"])
    body = await realm_content_cog._window_next(fr, kingdom, stack)
    assert "maya" in body, "kept civs are shown"
    assert "tupi" in body, "arriving civs are announced"
    assert "slave" in body, "dropping civs are announced"
    assert "+1 map: acropolis" in body, "the near-unlock hint rides the window"
    assert fr["alliances_next_nodata"] not in body


def test_the_template_version_rides_the_signature() -> None:
    """alliances-template-v1 : la VERSION du template fait partie de
    la matière — un déploiement qui change le rendu re-rend les
    panneaux même si la main n'a pas bougé."""
    base = SimpleNamespace(
        name="Aegis", civilizations=["tupi"], civilization_acquisitions={},
        voliere_grants={},
    )
    sig = realm_content_cog._alliance_signature(base, "fr")
    assert realm_content_cog._ALLIANCE_TEMPLATE_VERSION in sig, (
        "the template version is part of the panel's matter"
    )
    old = realm_content_cog._ALLIANCE_TEMPLATE_VERSION
    try:
        realm_content_cog._ALLIANCE_TEMPLATE_VERSION = "alliances:v3"
        assert realm_content_cog._alliance_signature(base, "fr") != sig, (
            "a template bump re-renders even an unchanged hand"
        )
    finally:
        realm_content_cog._ALLIANCE_TEMPLATE_VERSION = old


@pytest.mark.asyncio
async def test_the_boot_pass_applies_the_latest_template(monkeypatch) -> None:
    """La passe de BOOT re-rend les panneaux périmés : un déploiement
    s'applique lui-même, l'ancien rendu ne survit jamais."""
    calls: list[Any] = []

    async def _refresh(bot: Any, kingdom_ids: Any = None, locale: Any = "fr") -> int:
        calls.append((bot, kingdom_ids))
        return 3

    monkeypatch.setattr(realm_content_cog, "refresh_alliance_panels", _refresh)
    bot = SimpleNamespace(guilds=[SimpleNamespace(id="g1")])
    await realm_content_cog.boot_refresh_alliance_panels(bot)
    assert calls == [(bot, None)], "the boot pass refreshes every realm panel once"


@pytest.mark.asyncio
async def test_the_boot_pass_honors_the_journeys_gate(monkeypatch) -> None:
    """Journeys contract : BOTFORGE_KINGDOM_ALLIANCE_BOOT_PASS=off
    coupe la passe — une tâche de fond ne draine jamais dans SimCord,
    la passe reste ON en prod (env non réglé)."""
    monkeypatch.setenv("BOTFORGE_KINGDOM_ALLIANCE_BOOT_PASS", "off")
    called: list[Any] = []

    async def _refresh(bot: Any, kingdom_ids: Any = None, locale: Any = "fr") -> int:
        called.append(1)
        return 0

    monkeypatch.setattr(realm_content_cog, "refresh_alliance_panels", _refresh)
    await realm_content_cog.boot_refresh_alliance_panels(SimpleNamespace(guilds=[]))
    assert not called, "the journeys gate cuts the boot pass"


@pytest.mark.asyncio
async def test_the_panel_edit_wears_attachments_not_files() -> None:
    """edit-typefix-v1 (traceback 20:03) : Message.edit() n'a pas de
    paramètre ``files`` — l'edit d'une fiche portant la mosaïque doit
    passer les Files en ``attachments`` (le TypeError figeait le
    panneau 🏆 depuis son dernier envoi)."""
    marker = realm_content_cog._marker("alliances")
    edits: list[dict[str, Any]] = []

    class _Message:
        id = "m1"
        content = f"-# vieux rendu {marker}"

        async def edit(self, **kwargs: Any) -> None:  # noqa: A003
            edits.append(kwargs)

    class _Channel:
        def history(self, limit: int):
            async def _gen():
                yield _Message()

            return _gen()

        async def send(self, **kwargs: Any):
            raise AssertionError("an existing sheet is EDITED, never resent")

    mosaic = SimpleNamespace(filename="alliances.png")
    mid = await realm_content_cog._upsert_marked(
        _Channel(), "alliances", None, view=object(), files=[mosaic]
    )
    assert mid == "m1"
    assert len(edits) == 1
    assert "files" not in edits[0], "Message.edit() takes no files kwarg"
    assert edits[0]["attachments"] == [mosaic], "the mosaic rides attachments"


def test_the_pending_note_never_names_the_civ() -> None:
    """La note du tirage ne révèle RIEN — seule l'heure du retour
    voyage (fr et en), la civ cachée ne figure nulle part."""
    fr = voliere_engine.voliere_strings("fr")
    en = voliere_engine.voliere_strings("en")
    for strings in (fr, en):
        note = strings["civ_pending"].format(bird="Pigeon", ts=1770000000)
        assert "1770000000" in note, "the return stamp rides the note"
        assert "{" not in note
