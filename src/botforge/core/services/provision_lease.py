"""The provisioning lease: one writer per guild, across every process.

provision-lease-v1 (Drasah 19/12): the REINIT storms exposed the
whole class of bug — the boot tree pass, the mods' provisioning,
the healing cadences and the headless console all wrote the SAME
guild's channels and overwrites at once: gates lost mid-storm,
orphaned shells left at the root, pierced bands re-applied out of
order. The lease kills the class at the root: ONE writer at a
time per guild, every process included — the lock rides the shared
Redis (cross-process by construction, the same seam as the reinit
guard).

The charter:
- the structure writers (the boot tree pass, the console's actions)
  WAIT for their turn;
- the cadences (the mods' channel pass) SKIP when busy — the next
  pass converges, they never queue up;
- Redis down degrades, never blocks: a failed acquire logs LOUD
  and the caller proceeds WITHOUT the lease (the TTL is the
  backstop);
- reentrant per holder: a transaction (the console's discord-init)
  wraps its whole chain and its inner calls reuse the same token.
"""

from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger("botforge.provision_lease")

LEASE_SCOPE = "provision"
_LEASE_TTL = 120
_RETRY_DELAY = 5.0
# the wait timeout of the structure writers (a REINIT chain is long —
# the console's own calls run UNDER the transaction's token anyway)
_WAIT_TIMEOUT = 900.0

# the in-process holders: guild_id -> (token, depth) — the reentrancy
# ledger of the CURRENT process (Redis arbitrates between processes)
_HELD: dict[str, tuple[str, int]] = {}

# the UNLEASED sentinel: Redis is unavailable — proceed, loudly
_UNLEASED = ""


async def acquire_provision_lease(
    guild_id: str,
    holder: str,
    *,
    wait: bool = True,
    timeout: float = _WAIT_TIMEOUT,
    ttl: int = _LEASE_TTL,
) -> str | None:
    """Acquire the guild's provisioning lease.

    Returns the lease token (held), ``None`` when the lease is busy
    and ``wait`` is False (the cadence skips), or ``_UNLEASED`` when
    Redis is unavailable or the wait timed out (proceed without the
    lease — the TTL is the backstop).
    """
    held = _HELD.get(guild_id)
    if held is not None:
        _HELD[guild_id] = (held[0], held[1] + 1)
        return held[0]  # reentrant — this process already holds it
    from botforge.core.services.state import StateService

    service = StateService()
    deadline = asyncio.get_running_loop().time() + timeout
    while True:
        try:
            token = await service.acquire_lock(LEASE_SCOPE, str(guild_id), ttl)
        except Exception:
            logger.warning(
                "provision lease: the acquire failed (guild %s, %s) — proceeding WITHOUT the lease",
                guild_id,
                holder,
                exc_info=True,
            )
            return _UNLEASED
        if token:
            _HELD[guild_id] = (token, 1)
            return token
        if not wait:
            return None
        if asyncio.get_running_loop().time() >= deadline:
            logger.warning(
                "provision lease: the wait timed out (guild %s, %s) — proceeding WITHOUT the lease",
                guild_id,
                holder,
            )
            return _UNLEASED
        await asyncio.sleep(_RETRY_DELAY)


async def release_provision_lease(guild_id: str, token: str | None) -> None:
    """Release the lease (the outermost holder frees Redis; best-effort)."""
    if not token:
        return
    held = _HELD.get(guild_id)
    if held is not None and held[0] == token:
        if held[1] <= 1:
            del _HELD[guild_id]
        else:
            _HELD[guild_id] = (token, held[1] - 1)
            return
    from botforge.core.services.state import StateService

    try:
        await StateService().release_lock(LEASE_SCOPE, str(guild_id), token)
    except Exception:
        logger.warning(
            "provision lease: the release failed (guild %s) — the TTL frees it",
            guild_id,
            exc_info=True,
        )


__all__ = ["acquire_provision_lease", "release_provision_lease"]