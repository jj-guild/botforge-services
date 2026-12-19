"""Unit tests for the native Discord locale seam's guild default.

Rule under test (Drasah 19/12): French is the guild DEFAULT — English
is the explicit opt-in (the stored `set_locale` choice), never the
accidental fallback. Discord's `preferred_locale` is a hard-coded
`en-US` on non-Community guilds, so an English report is never a
choice the seam trusts; a French report confirms the default.
"""

from __future__ import annotations

import discord

from botforge.discord.locales import guild_locale, guild_locale_by_id, normalize


class _Guild:
    def __init__(self, preferred_locale: object) -> None:
        self.preferred_locale = preferred_locale


class _RaisingGuild:
    @property
    def preferred_locale(self) -> str:
        raise RuntimeError("boom")


def test_normalize_maps_raw_locales_onto_the_catalog() -> None:
    assert normalize("fr") == "fr"
    assert normalize("fr-FR") == "fr"
    assert normalize(discord.Locale.french) == "fr"
    assert normalize("en-US") == "en"


def test_normalize_falls_back_to_french() -> None:
    assert normalize("ja") == "fr"
    assert normalize(None) == "fr"
    assert normalize("") == "fr"


def test_guild_locale_is_french_by_default() -> None:
    assert guild_locale(_Guild("fr")) == "fr"
    assert guild_locale(_Guild(discord.Locale.french)) == "fr"
    assert guild_locale(_Guild("en-US")) == "fr"  # hard-coded, never a choice


def test_guild_locale_is_french_on_any_failure() -> None:
    assert guild_locale(None) == "fr"
    assert guild_locale(_RaisingGuild()) == "fr"
    assert guild_locale(object()) == "fr"  # no preferred_locale attribute


class _Bot:
    def get_guild(self, guild_id: int) -> object:
        return _Guild("fr") if guild_id == 1 else None


class _RaisingBot:
    def get_guild(self, guild_id: int) -> object:
        raise RuntimeError("boom")


def test_guild_locale_by_id_resolves_the_live_guild() -> None:
    assert guild_locale_by_id(_Bot(), "1") == "fr"


def test_guild_locale_by_id_is_french_on_any_failure() -> None:
    assert guild_locale_by_id(_Bot(), "2") == "fr"  # guild not in cache
    assert guild_locale_by_id(_Bot(), "not-a-number") == "fr"  # invalid id
    assert guild_locale_by_id(_Bot(), "") == "fr"  # empty id
    assert guild_locale_by_id(object(), "1") == "fr"  # no get_guild
    assert guild_locale_by_id(_RaisingBot(), "1") == "fr"  # read error
