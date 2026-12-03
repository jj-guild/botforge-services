"""External-services battery for the realtime provider (librematch).

The live-data upstream: librematch through the Worlds Edge API
(``LIBREMATCH_BASE_URL``, default the public API). Each check
verifies real API access AND the response-shape mappings (a shape
change upstream fails the battery). The lobby websocket went
with its provider (owner 2026-12-02 - the in-house realtime layer
is issue #461).
"""

from __future__ import annotations

import os

from botforge.core_process.external_checks import CheckResult, _run_check, register_battery


async def _check_librematch_lobbies() -> None:
    from botforge.ext_librematch.adapter import DEFAULT_BASE_URL, LibrematchAdapter

    adapter = LibrematchAdapter(base_url=os.environ.get("LIBREMATCH_BASE_URL", DEFAULT_BASE_URL))
    lobbies = await adapter.fetch_lobbies()
    if not isinstance(lobbies, list):
        raise AssertionError(f"lobby payload not a list: {type(lobbies)!r}")
    for lobby in lobbies:
        if "lobby_id" not in lobby and "id" not in lobby:
            raise AssertionError(f"lobby entry missing its id mapping: {sorted(lobby)[:8]}")


async def _check_librematch_leaderboard() -> None:
    from botforge.ext_librematch.adapter import DEFAULT_BASE_URL, LibrematchAdapter

    adapter = LibrematchAdapter(base_url=os.environ.get("LIBREMATCH_BASE_URL", DEFAULT_BASE_URL))
    stats = await adapter.player_stats("1")
    del stats  # reachability + no mapping exception is enough for a fake profile


async def librematch_battery() -> list[CheckResult]:
    """Run the librematch checks; all of them, whatever happens."""
    return [
        await _run_check("librematch", "lobbies-shape", _check_librematch_lobbies),
        await _run_check("librematch", "leaderboard-reachability", _check_librematch_leaderboard),
    ]


register_battery("librematch", librematch_battery)
