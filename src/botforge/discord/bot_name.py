"""The bot's own display name (owner 2026-12-01: never show the project name).

BotForge is the GitHub project's name, never the bot's. Every
user-facing surface titles with the bot's Discord display name —
the /home menu, the startup announcement, the admin DM panel — read
through this one helper so the naming stays single-sourced.
"""

from __future__ import annotations

from typing import Any

FALLBACK_NAME = "Bot"


def bot_display_name(client: Any) -> str:
    """Return the bot's display name, degrading to a neutral word."""
    user = getattr(client, "user", None)
    name = str(getattr(user, "display_name", "") or getattr(user, "name", "") or "")
    return name.strip() or FALLBACK_NAME


def substitute_bot_name(text: str, client: Any) -> str:
    """Replace a ``{bot}`` placeholder with the bot's display name."""
    return text.replace("{bot}", bot_display_name(client))
