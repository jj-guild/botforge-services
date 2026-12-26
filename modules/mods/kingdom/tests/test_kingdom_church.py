"""eglise-v1 (Drasah 02/12) — l'Église : le clocher de la saison.

Un salon silencieux, UN pin vivant, AUCUNE cloche. La frise (Avant |
🔶 Maintenant | Après, UN MOT PAR CASE) lit le CALENDRIER lui-même —
les crons de la config, les fenêtres du Jour du Seigneur, le verdict,
le FFA — jamais une copie dérivée. Le masque de format est gratuit :
Rapide/Blitz éteignent les drapeaux dans la config VIVANTE et la frise
rétrécit toute seule.

Le pin déclare ``live`` (live-pin-v1) : geste + passe 5 min, jamais
une photo figée. Le registre des mariages liste les unions ACTIVES du
ROYAUME du joueur (pas du serveur entier) — lecture pure.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from typing import Any

UTC = timezone.utc


def _season(**kwargs: Any) -> NS:
    """A season doc — the fields the frise reads."""
    base = dict(
        started_at=datetime(2026, 12, 4, 19, 0, tzinfo=UTC),  # a Friday
        weeks=3,
        current_cycle=2,
        current_age_key="feudal_age",
        phase="started",
        format="classic",
        finished=False,
        beta_name=None,
        beta_age_at=None,
        beta_cycle_slots=[],
        beta_end_at=None,
    )
    base.update(kwargs)
    return NS(**base)


def _strings() -> dict[str, str]:
    from botforge.mods.kingdom.cogs.kingdom.church import church_strings

    return church_strings("fr")


def _now_tuesday() -> datetime:
    # Monday 7 Dec 2026, 10:30 UTC — inside week 2 of the test season
    return datetime(2026, 12, 7, 10, 30, tzinfo=UTC)


# ---------------------------------------------------------------------------
# The frise — the calendar's own slots
# ---------------------------------------------------------------------------


def test_a_midweek_classic_pin_reads_the_current_age() -> None:
    """Week 2, Tuesday: the present is the age, the effects are the epoch DATA."""
    from botforge.mods.kingdom.cogs.kingdom.church import church_timeline
    from botforge.mods.kingdom.config import default_season_config

    timeline = church_timeline(default_season_config(), _season(), _now_tuesday(), "fr")
    assert timeline["stage"] == "age", "week 2 midweek — the age is the present"
    assert timeline["stage_label"] == "Âge féodal"
    assert any("niveau 3" in line for line in timeline["context"]), "the epoch gaia level (data)"
    assert any("royaume" in line for line in timeline["context"]), "the epoch tech bullets (data)"
    # the frise's cases: the last heartbeat (the closed cycle slot) and
    # the next instant (Wednesday's age switch) — the calendar's own slots
    assert timeline["avant"] == "Cycle 1"
    assert timeline["apres"] == "Âge des châteaux"
    assert timeline["next_at"] is not None
    assert timeline["beta"] is False


def test_the_lords_day_window_is_the_present_when_open() -> None:
    """Inside the Sunday→Monday window, the visible stage IS the window."""
    from botforge.mods.kingdom.cogs.kingdom.church import church_timeline
    from botforge.mods.kingdom.config import default_season_config

    # Sunday 13 Dec 23:40 — the slot just switched, the window is open
    now = datetime(2026, 12, 13, 22, 40, tzinfo=UTC)
    timeline = church_timeline(default_season_config(), _season(current_cycle=3), now, "fr")
    assert timeline["stage"] == "lords_day"
    assert timeline["stage_label"] == "Jour du Seigneur"
    assert any("aucune attaque" in line.lower() for line in timeline["context"])
    # the window's own opening slot is the heartbeat, NOT the Avant case
    assert timeline["avant"] == "Âge féodal"


def test_a_closed_window_stays_the_avant_case() -> None:
    """After the window closes, it remains the last thing that happened."""
    from botforge.mods.kingdom.cogs.kingdom.church import church_timeline
    from botforge.mods.kingdom.config import default_season_config

    # Monday 14 Dec 11:00 UTC (noon Paris) — the window closed at 10:00
    now = datetime(2026, 12, 14, 11, 0, tzinfo=UTC)
    timeline = church_timeline(default_season_config(), _season(current_cycle=3), now, "fr")
    assert timeline["stage"] == "age"
    assert timeline["avant"] == "Jour du Seigneur", "the closed window stays the Avant case"


def test_the_last_age_is_the_summit() -> None:
    """The imperial age carries the « no age after » bullet."""
    from botforge.mods.kingdom.cogs.kingdom.church import church_timeline
    from botforge.mods.kingdom.config import default_season_config

    timeline = church_timeline(
        default_season_config(), _season(current_age_key="imperial_age"), _now_tuesday(), "fr"
    )
    assert timeline["stage"] == "age"
    assert timeline["stage_label"] == "Âge impérial"
    assert any("plus aucun âge" in line for line in timeline["context"])


def test_the_verdict_is_the_last_upcoming_slot() -> None:
    """The verdict rides the frise as the season's last instant."""
    from botforge.mods.kingdom.cogs.kingdom.church import church_timeline
    from botforge.mods.kingdom.config import default_season_config

    timeline = church_timeline(default_season_config(), _season(), _now_tuesday(), "fr")
    labels = [label for _at, label in timeline["upcoming"]]
    assert "Verdict" in labels, "the verdict is an upcoming slot"
    assert timeline["end_at"] is not None, "the fin-de-saison countdown has its instant"


def test_setup_phase_is_the_draft_starter_stage() -> None:
    """The setup phase: the Début de saison block, the parcours bullets."""
    from botforge.mods.kingdom.cogs.kingdom.church import church_timeline
    from botforge.mods.kingdom.config import default_season_config

    timeline = church_timeline(
        default_season_config(),
        _season(
            phase="setup",
            current_cycle=1,
            current_age_key="dark_age",
            started_at=datetime(2026, 12, 11, 19, 0, tzinfo=UTC),  # not started yet
        ),
        _now_tuesday(),
        "fr",
    )
    assert timeline["stage"] == "setup"
    assert timeline["stage_label"] == "Début de saison"
    assert any("Draft Starter" in line for line in timeline["context"])
    assert timeline["avant"] == "Préparation", "before the start, the preparation case"


def test_a_finished_season_shows_the_ended_stage() -> None:
    """A finished season: the verdict passed, no upcoming slot."""
    from botforge.mods.kingdom.cogs.kingdom.church import church_timeline
    from botforge.mods.kingdom.config import default_season_config

    timeline = church_timeline(default_season_config(), _season(finished=True), _now_tuesday(), "fr")
    assert timeline["stage"] == "ended"
    assert timeline["stage_label"] == "Saison finie"
    assert timeline["next_at"] is None, "the verdict passed — nothing is upcoming"
    assert timeline["end_at"] is None, "no fin-de-saison countdown once over"
    assert timeline["apres"] == "", "the Après case is empty once over"


def test_a_seasonless_guild_waits() -> None:
    """No season: the pin renders the waiting stage, never raises."""
    from botforge.mods.kingdom.cogs.kingdom.church import church_timeline
    from botforge.mods.kingdom.config import default_season_config

    timeline = church_timeline(default_season_config(), None, _now_tuesday(), "fr")
    assert timeline["stage"] == "waiting"
    assert timeline["next_at"] is None


# ---------------------------------------------------------------------------
# The format mask — Rapide/Blitz shrink the frise by DATA
# ---------------------------------------------------------------------------


def _blitz_config() -> Any:
    """The default config with the blitz overlay applied (the launch path)."""
    from botforge.mods.kingdom.config import apply_season_format, default_season_config

    config = default_season_config()
    apply_season_format(config, "blitz")
    return config


def test_the_blitz_frise_shrinks_without_a_single_branch() -> None:
    """Blitz: no ages, no window, no FFA — the frise reads the flags."""
    from botforge.mods.kingdom.cogs.kingdom.church import church_timeline

    season = _season(
        weeks=1,
        current_cycle=1,
        current_age_key="dark_age",
        format="blitz",
        started_at=datetime(2026, 12, 7, 0, 0, tzinfo=UTC),  # the blitz just launched
    )
    timeline = church_timeline(_blitz_config(), season, _now_tuesday(), "fr")
    labels = [label for _at, label in timeline["upcoming"]]
    assert timeline["stage"] == "cycle", "no ages — the cycle is the present"
    assert "Verdict" in labels
    assert "Jour du Seigneur" not in labels, "lords day is OFF by the overlay"
    assert "FFA" not in labels, "the FFA is OFF by the overlay"
    assert all(label != "Âge féodal" for label in labels), "the ages are OFF by the overlay"
    assert any("Blitz" in line for line in timeline["context"]), "the format recap bullets"


# ---------------------------------------------------------------------------
# The beta plan — the explicit slots ARE the frise
# ---------------------------------------------------------------------------


def test_a_beta_season_reads_the_plan_and_flags_the_next_button() -> None:
    """A beta: the explicit slots (age, cycles, end) drive the frise."""
    from botforge.mods.kingdom.cogs.kingdom.church import church_timeline
    from botforge.mods.kingdom.config import default_season_config

    now = datetime(2026, 12, 4, 20, 0, tzinfo=UTC)  # T0+1h
    season = _season(
        phase="started",
        current_cycle=1,
        current_age_key="dark_age",
        started_at=now - timedelta(hours=1),
        beta_name="now",
        beta_age_at=now + timedelta(hours=3),
        beta_cycle_slots=[now + timedelta(hours=9), now + timedelta(hours=33)],
        beta_end_at=now + timedelta(hours=51),
    )
    timeline = church_timeline(default_season_config(), season, now, "fr")
    assert timeline["beta"] is True, "the Next button rides the beta flag"
    labels = [label for _at, label in timeline["upcoming"]]
    assert "Âge féodal" in labels, "the beta age slot"
    assert "Verdict" in labels, "the beta official end"
    assert timeline["avant"] == "Lancement"


def test_the_beta_window_is_the_present_inside_its_two_hours() -> None:
    """Inside a beta cycle's 2h window, the stage is the Jour du Seigneur."""
    from botforge.mods.kingdom.cogs.kingdom.church import church_timeline
    from botforge.mods.kingdom.config import default_season_config

    now = datetime(2026, 12, 4, 20, 0, tzinfo=UTC)
    slot = now + timedelta(hours=1)
    season = _season(
        phase="started",
        current_cycle=1,
        current_age_key="dark_age",
        started_at=now - timedelta(hours=2),
        beta_name="now",
        beta_age_at=now - timedelta(hours=1),
        beta_cycle_slots=[slot],
        beta_end_at=now + timedelta(hours=50),
    )
    timeline = church_timeline(default_season_config(), season, slot + timedelta(minutes=30), "fr")
    assert timeline["stage"] == "lords_day", "the beta window is open"


# ---------------------------------------------------------------------------
# The register — the kingdom's ACTIVE marriages, nothing else
# ---------------------------------------------------------------------------


def test_the_register_lists_only_the_kingdoms_active_unions() -> None:
    """The viewer's kingdom, married lords only, royal marker included."""
    from botforge.mods.kingdom.cogs.kingdom.church import church_registre_lines

    strings = _strings()
    mine = NS(kingdom_id="k1", left=False, married_civilization="Celtes", royal_marriage=False, display_name="Drasah")
    royal = NS(kingdom_id="k1", left=False, married_civilization="Francs", royal_marriage=True, display_name="Le Roi")
    other = NS(kingdom_id="k2", left=False, married_civilization="Shu", royal_marriage=False, display_name="Ennemi")
    gone = NS(kingdom_id="k1", left=True, married_civilization="Vikings", royal_marriage=False, display_name="Parti")
    single = NS(kingdom_id="k1", left=False, married_civilization=None, royal_marriage=False, display_name="Célib")
    lines = church_registre_lines([mine, royal, other, gone, single], "k1", strings)
    assert len(lines) == 2, "only the kingdom's married, non-left lords"
    assert any("Drasah" in line and "Celtes" in line for line in lines)
    assert any("Roi" in line and "👑" in line for line in lines), "the royal marker"
    assert not any("Ennemi" in line or "Parti" in line or "Célib" in line for line in lines)


def test_an_empty_register_degrades_to_the_empty_line() -> None:
    from botforge.mods.kingdom.cogs.kingdom.church import church_registre_lines

    lines = church_registre_lines([], "k1", _strings())
    assert lines == []


# ---------------------------------------------------------------------------
# The declarations — the pin, the register, the next preview
# ---------------------------------------------------------------------------


def test_every_church_surface_is_declared_in_views_yaml() -> None:
    """#381 ruling 1: every surface carries its id — declared, always."""
    import yaml  # noqa: F401  (conf files are plain data)

    conf = yaml.safe_load(open(Path(__file__).parents[1] / "conf" / "views.yaml", encoding="utf-8"))
    declared = set((conf.get("views") or {}).keys())
    from botforge.mods.kingdom.cogs.kingdom.church import (
        CHURCH_NEXT_KEY,
        CHURCH_PIN_KEY,
        CHURCH_REGISTRE_KEY,
    )

    for key in (CHURCH_PIN_KEY, CHURCH_REGISTRE_KEY, CHURCH_NEXT_KEY):
        assert key in declared, f"{key} must be declared in conf/views.yaml"


def test_the_church_channel_is_declared_for_the_players() -> None:
    """The #eglise salon: the kingdom group, the player roles (eglise-v1)."""
    import yaml  # noqa: F401  (conf files are plain data)

    conf = yaml.safe_load(open(Path(__file__).parents[1] / "conf" / "mod.yaml", encoding="utf-8"))
    channels = {item["key"]: item for item in (conf.get("channels") or [])}
    church = channels.get("church")
    assert church is not None, "the church channel must be declared"
    assert church["group"] == "kingdom"
    assert church["access"]["everyone_view"] is False, "the invariant: no @everyone view"


def test_the_church_pin_registers_live() -> None:
    """live-pin-v1: the church pin declares live — a mirror, never a snapshot."""
    from botforge.discord.static_pins import registered_static_pins, reset_static_pins
    from botforge.mods.kingdom.cogs import register

    reset_static_pins()
    try:
        register(NS(message_registry=None), None)
        specs = {spec.key: spec for spec in registered_static_pins()}
        spec = specs.get("panel:mod:kingdom:church")
        assert spec is not None, "the church pin must be registered"
        assert spec.live is True, "the church pin is a live pin (eglise-v1)"
    finally:
        reset_static_pins()


def test_the_church_buttons_are_restart_proof() -> None:
    """The registre and next buttons ride the pin's namespace."""
    from botforge.mods.kingdom.cogs.kingdom.church import church_dynamic_items

    items = church_dynamic_items()
    assert tuple(item.__name__ for item in items) == ("ChurchRegistreButton", "ChurchNextButton")
