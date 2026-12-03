"""The dead-letter answer: no component click dies in silence (#433).

The silent-failure signature our skill documents: a click that
matches no registered dynamic item and no in-memory view produces NO
callback, NO log — the interaction just expires and the user stares
at a dead button. This module is the catch-all: every component
interaction is watched; when nobody answers within the grace window
(a compliant handler defers FIRST — the 3-second rule — so an
unanswered interaction after the window is a dead letter), the bot
answers the expiry note and LOGS the orphan custom_id — a readable
dead-letter, never silence.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import discord

logger = logging.getLogger("botforge.discord.dead_letter")

GRACE_S = 2.0
"""How long the real handlers own the interaction before the
catch-all claims the orphan — a compliant handler defers inside its
first statements, well under this window."""

_EXPIRED_KEY = "ui.wizard.expired"
_EXPIRED_FALLBACK = "This session expired — restart the flow."

_BACKGROUND: set[asyncio.Task[None]] = set()


def schedule_dead_letter_check(bot: Any, interaction: discord.Interaction) -> None:
    """Watch one component interaction; answer the orphan, log it."""
    if getattr(interaction, "type", None) is not discord.InteractionType.component:
        return
    data: Any = interaction.data or {}
    custom_id = data.get("custom_id", "") if isinstance(data, dict) else getattr(data, "custom_id", "")
    if not custom_id:
        return
    async def _check() -> None:
        await asyncio.sleep(GRACE_S)
        if interaction.response.is_done():
            return
        user = getattr(interaction, "user", None)
        logger.warning(
            "DEAD LETTER component custom_id=%r user=%s guild=%s — no handler answered, "
            "the expiry note goes out",
            str(custom_id),
            str(getattr(user, "id", "")),
            str(interaction.guild_id),
        )
        try:
            await interaction.response.send_message(_expired_message(bot, interaction), ephemeral=True)
        except Exception:
            logger.info("DEAD LETTER: the answer failed (benign — expired interaction)", exc_info=True)

    task = asyncio.create_task(_check())
    _BACKGROUND.add(task)
    task.add_done_callback(_BACKGROUND.discard)


def _expired_message(bot: Any, interaction: discord.Interaction) -> str:
    """Return the i18n expiry note in the clicker's client language."""
    catalog = getattr(bot, "messages", None)
    if catalog is None:
        from botforge.core.services.i18n import MessageCatalog

        config = getattr(bot, "config", None)
        catalog = MessageCatalog(str(getattr(config, "config_dir", "config")) or "config")
    from botforge.discord.locales import interaction_locale

    locale = interaction_locale(interaction)
    rendered = str(catalog.render(_EXPIRED_KEY, locale))
    return rendered if rendered != _EXPIRED_KEY else _EXPIRED_FALLBACK
