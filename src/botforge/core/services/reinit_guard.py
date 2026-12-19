"""The reinit guard: one guild's provisioning freeze.

A discord-init REINIT runs headless while the LIVE bot keeps serving
the same guild — its healing passes (the mod's self-heal, the season
refresher) would re-create the very surfaces the nuke just deleted,
RACING the console's own install (two creators, duplicated channels
and pins — the 2026-12-05 merlin incident). The console arms the
guard before the nuke and clears it when the chain ends; every
healing cadence skips a guarded guild. The flag rides Redis with a
TTL: a crashed run can never brick the healing forever.
"""

from __future__ import annotations

import logging

logger = logging.getLogger("botforge.reinit_guard")

_KEY_PREFIX = "botforge:reinit:"
# the TTL is the safety net: a console run that dies mid-chain leaves
# the flag behind — 30 minutes later the healing resumes on its own
_DEFAULT_TTL = 30 * 60


async def set_reinit_guard(guild_id: str, ttl: int = _DEFAULT_TTL) -> bool:
    """Arm the guard for one guild (best-effort: a failed write warns)."""
    from botforge.core.services.state import RedisStateStore

    try:
        store = RedisStateStore()
        return await store.set(_KEY_PREFIX + str(guild_id), "1", ttl=ttl)
    except Exception:
        logger.warning("reinit guard: arming failed (guild %s) — best-effort", guild_id, exc_info=True)
        return False


async def clear_reinit_guard(guild_id: str) -> None:
    """Disarm the guard (best-effort: the TTL is the backstop)."""
    from botforge.core.services.state import RedisStateStore

    try:
        store = RedisStateStore()
        await store.delete(_KEY_PREFIX + str(guild_id))
    except Exception:
        logger.warning("reinit guard: clearing failed (guild %s) — the TTL is the backstop", guild_id, exc_info=True)


async def reinit_in_progress(guild_id: str) -> bool:
    """Whether the guild's provisioning is frozen (redis down = not frozen)."""
    from botforge.core.services.state import RedisStateStore

    try:
        store = RedisStateStore()
        return await store.get(_KEY_PREFIX + str(guild_id)) is not None
    except Exception:
        logger.warning(
            "reinit guard: the read failed (guild %s) — assuming NOT frozen", guild_id, exc_info=True
        )
        return False


__all__ = ["clear_reinit_guard", "reinit_in_progress", "set_reinit_guard"]
