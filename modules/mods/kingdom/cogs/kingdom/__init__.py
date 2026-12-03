"""The kingdom mod's cog package (§7 cogs) — the mod's Discord layer.

Lifecycle hooks (all optional, all idempotent — see
botforge.core.services.mod_entrypoint): the core calls ``register`` at
bot build time, ``setup_hook`` after a restart to re-register persistent
UI, ``close`` on shutdown. Hooks degrade quietly when their stack
(Mongo, Redis, providers) is not configured.
"""

from __future__ import annotations

from typing import Any


def register(bot: Any, config: Any) -> None:
    """Wire the cog onto the bot: views, admin sections - never a command.

    Only /home and /admin stay in the command list (owner 2026-12-01:
    "on déclare uniquement /home et /admin, tout le reste est
    accessible depuis /home ou /admin") - the mod's surfaces ride the
    declared menus, the generated placeholder command is gone.
    """
    del bot, config


def setup_hook(bot: Any) -> None:
    """Re-register persistent UI after a restart (dynamic items, views)."""


def close(bot: Any) -> None:
    """Stop the mod's background tasks (best-effort)."""
