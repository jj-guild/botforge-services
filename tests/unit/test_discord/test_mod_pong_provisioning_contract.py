"""The provisioning contract pins: what the platform filter must keep.

The 2026-12-16 empty-folder incident (#510): a mod that declares its own
standard surfaces (general/admin/seasons/candidates/participants) had them
silently dropped from the provisioning spec — the scope category came out
empty on every install/repair pass, and the counted reply read
9 group channels + 3 categories as "12 channels". These pins hold the
platform filter to its documented contract: a declared standard key KEEPS
the mod's own declaration, the defaults ride only the absent keys.
"""

from __future__ import annotations

from typing import Any

from botforge.core.services.mod_definition import ChannelCategoryDef
from botforge.discord.mods_forum import _seasonal_standard_channels


class _Definition:
    """A duck-typed ModDefinition: the filter reads two attributes."""

    def __init__(self, channels: tuple[ChannelCategoryDef, ...], seasonal: bool) -> None:
        self.channel_categories = channels
        self.seasonal = seasonal


def _chan(key: str, display: str, **kwargs: Any) -> ChannelCategoryDef:
    return ChannelCategoryDef(key=key, display_name=display, description=display, **kwargs)


def test_a_mods_declared_standard_channels_survive_the_filter() -> None:
    declared = (
        _chan("general", "🚪 accueil"),
        _chan("admin", "🔒 admin", admin_only=True),
        _chan("seasons", "🏆 tournois"),
        _chan("candidates", "🧡 candidats"),
        _chan("participants", "👥 participants"),
        _chan("announcements", "📣 annonces-pong", group="ladder"),
        _chan("settings", "⚙️ paramètres", group="admin"),
    )
    out = _seasonal_standard_channels(_Definition(declared, seasonal=True))
    # every declared entry rides along, in the declared order — the
    # standard keys are NOT dropped and NOT re-injected as defaults
    assert [str(channel.key) for channel in out] == [str(channel.key) for channel in declared]
    by_key = {str(channel.key): channel for channel in out}
    assert by_key["general"].display_name == "🚪 accueil"
    assert by_key["admin"].admin_only is True


def test_the_undeclared_standard_surfaces_are_injected() -> None:
    declared = (_chan("announcements", "📣 annonces-pong", group="ladder"),)
    out = _seasonal_standard_channels(_Definition(declared, seasonal=True))
    assert {str(channel.key) for channel in out} == {
        "announcements",
        "general",
        "admin",
        "seasons",
        "candidates",
        "participants",
    }


def test_a_permanent_mod_gets_the_back_end_pair_only() -> None:
    declared = (_chan("announcements", "📣 annonces-pong", group="ladder"),)
    out = _seasonal_standard_channels(_Definition(declared, seasonal=False))
    assert {str(channel.key) for channel in out} == {"announcements", "general", "admin"}
