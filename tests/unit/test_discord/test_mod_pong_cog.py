"""The pong cog's Discord wiring: the platform-side seam.

R6 (tests/architecture/test_layering.py) keeps every discord import out
of the mod's own tree outside its cogs, so the declared-action wiring
assertion lives here — with the platform's discord tests — instead of
modules/mods/pong/tests (botforge-services#440).
"""

from __future__ import annotations

from typing import Any

from botforge.core.services.mod_entrypoint import load_mod_package
from botforge.core.services.mod_layout import default_repo_root
from botforge.discord.views_routing import action_is_wired


def test_the_cog_registers_no_command_and_wires_the_declared_action() -> None:
    """D-PONG-037 (owner direction 2026-11-24): the cog adds NO slash command
    (the surface rides /home, /admin and the auto-generated menus) and wires
    the one declared action (config/mods/pong.views.yaml) instead."""
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs

    added: list[Any] = []

    class _Tree:
        def add_command(self, command: Any) -> None:
            added.append(command)

    class _Bot:
        tree = _Tree()

    cogs.register(_Bot(), None)  # type: ignore[arg-type]
    assert not added
    assert action_is_wired("menu:mod:pong", "register")
