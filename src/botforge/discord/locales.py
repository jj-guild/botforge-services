"""Native Discord locales: the single resolution seam for every surface.

Discord already owns localization, per guild and per user:

- a guild carries ``guild.preferred_locale`` (Server Settings → Language;
  non-Community guilds report a hard-coded ``en-US`` that is NOT a choice);
- a user carries ``interaction.locale`` (the client's own language).

The platform stores its own EXPLICIT choice (the ``set_locale`` seam) on
top of the native signals. The default is FRENCH (Drasah 19/12: French
is the Kingdom default — English is the opt-in you set, never the
accident you fall back on): a guild that wants English stores the
choice, a user's own English client stays English for their surfaces.

Mapping: Discord locales are BCP-47 (``fr``, ``en-US``…); the catalog
carries ``en`` and ``fr``. Anything not carried resolves to French.
"""

from __future__ import annotations

import discord

SUPPORTED = ("en", "fr")


def normalize(raw: object) -> str:
    """Map one raw Discord locale onto the catalog (en/fr, fr fallback)."""
    try:
        code = str(raw or "").split("-")[0].lower()
    except Exception:
        return "fr"
    return code if code in SUPPORTED else "fr"


def guild_locale(guild: discord.Guild | None) -> str:
    """Return the guild's default locale — FRENCH (the platform default).

    Drasah 19/12: French is the DEFAULT, English the opt-in. Discord's
    ``preferred_locale`` never carries a trustworthy English choice
    (non-Community guilds report a hard-coded ``en-US``), so the
    native signal only ever CONFIRMS French — a guild that wants
    English stores the explicit choice (``set_locale``, read by
    ``stored_guild_locale``). Fail-safe by construction, never raises.
    """
    del guild
    return "fr"


def interaction_locale(interaction: discord.Interaction) -> str:
    """Return the locale of an interaction-driven (ephemeral) surface.

    The clicker's own client language wins — Discord localizes slash
    commands the same way — then the guild's default (French).
    """
    client_code = normalize(getattr(interaction, "locale", None))
    if client_code in SUPPORTED:
        return client_code
    return "fr"


def guild_locale_by_id(bot: object, guild_id: str) -> str:
    """Resolve a guild's default locale from its id — French (the default)."""
    del bot, guild_id
    return "fr"


async def stored_guild_locale(bot: object, guild_id: str) -> str:
    """Resolve a guild's effective locale: the STORED choice first.

    The stored choice (``set_locale``) is the guild's explicit opt-in —
    the ONLY way a guild renders English; the guilds that never
    picked are French (the default, Drasah 19/12). The content
    surfaces (the posts, the per-locale reads) resolve through this
    seam.
    """
    logs = getattr(bot, "logs_service", None)
    if logs is not None and guild_id:
        try:
            stored = str(await logs.get_locale(guild_id) or "")
            if stored in SUPPORTED:
                return stored
        except Exception:  # noqa: S110 - degrade to the default
            pass
    return "fr"


__all__ = [
    "SUPPORTED",
    "guild_locale",
    "guild_locale_by_id",
    "interaction_locale",
    "normalize",
    "stored_guild_locale",
]
