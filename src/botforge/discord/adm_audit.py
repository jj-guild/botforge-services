"""adm-audit-v1 — the ADM's machine dump of the guild's live architecture.

The ADM (Drasah's simulator canvas) never invents: every salon, role
and gate it renders must come from a machine-readable dump of the
DEPLOYED Discord — zero human transcription. This module produces that
dump: roles (real order), categories with their children (real
positions), per-target overwrites (the gates), the installed mods and
the machine room. READ-ONLY by construction: no edit, no
set_permissions, no delete. Two entry points share it — the console
button (a registered console action) and the headless CLI
(botforge.cli.console_ops adm-audit).
"""

from __future__ import annotations

import datetime
import io
import json
import logging
import os
import re
from typing import Any

import discord

logger = logging.getLogger("botforge.discord.adm_audit")

AUDIT_SOURCE = "adm-audit-v1"

_NS = "console"


def _overwrite_flags(overwrite: Any) -> dict[str, bool | None]:
    """Read one overwrite's visibility flags (None = inherit)."""
    return {
        "view_channel": getattr(overwrite, "view_channel", None),
        "send_messages": getattr(overwrite, "send_messages", None),
        "read_message_history": getattr(overwrite, "read_message_history", None),
    }


def _target_entry(guild: discord.Guild, target_id: int, is_role: bool) -> dict[str, Any]:
    """Describe one overwrite target: everyone, a role, or a member."""
    kind = "everyone" if target_id == guild.default_role.id else ("role" if is_role else "member")
    name = "@everyone"
    if kind == "role":
        role = guild.get_role(target_id)
        name = str(role.name) if role is not None else ""
    elif kind == "member":
        member = guild.get_member(target_id)
        name = str(member.name) if member is not None else ""
    return {"kind": kind, "id": target_id, "name": name}


def _channel_overwrites(guild: discord.Guild, channel: Any) -> list[dict[str, Any]]:
    """Dump a channel's overwrites (real discord.py shape or the mock store)."""
    entries: list[dict[str, Any]] = []
    real = getattr(channel, "overwrites", None)
    if isinstance(real, dict):
        for target, overwrite in real.items():
            entry = _target_entry(guild, int(getattr(target, "id", 0)), isinstance(target, discord.Role))
            entry.update(_overwrite_flags(overwrite))
            entries.append(entry)
    else:
        stored = getattr(channel, "_permissions", None) or {}
        for (target_id, is_role), overwrite in stored.items():
            entry = _target_entry(guild, int(target_id), bool(is_role))
            entry.update(_overwrite_flags(overwrite))
            entries.append(entry)
    return sorted(entries, key=lambda e: (e["kind"], e["id"]))


def _channel_entry(guild: discord.Guild, channel: Any, *, with_children: bool = False) -> dict[str, Any]:
    """Dump one channel: id, name, type, real order, gates (and children)."""
    entry: dict[str, Any] = {
        "id": int(channel.id),
        "name": str(channel.name),
        "type": str(getattr(channel, "type", "")),
        "position": int(getattr(channel, "position", 0)),
        "overwrites": _channel_overwrites(guild, channel),
    }
    if with_children:
        children = sorted(
            getattr(channel, "channels", ()) or (),
            key=lambda child: (int(getattr(child, "position", 0)), int(child.id)),
        )
        entry["channels"] = [_channel_entry(guild, child) for child in children]
    return entry


def _role_entry(role: Any) -> dict[str, Any]:
    """Dump one role: id, name, real order, flags, permissions value."""
    permissions = getattr(role, "permissions", None)
    return {
        "id": int(role.id),
        "name": str(role.name),
        "position": int(getattr(role, "position", 0)),
        "managed": bool(getattr(role, "managed", False)),
        "hoist": bool(getattr(role, "hoist", False)),
        "permissions": int(getattr(permissions, "value", 0)),
    }


async def build_adm_audit(guild: discord.Guild, bot: discord.Client | None = None) -> dict[str, Any]:
    """Dump the guild's live architecture — strictly read-only.

    Everything the ADM canvas renders comes from here: the machine
    room, the installed mods, the roles in their real order, the
    categories and channels in their real positions, and every gate
    (per-target overwrites). No write ever happens — a second call
    returns the same guild unchanged.
    """
    registry = getattr(bot, "registry", None)
    enabled = registry.enabled() if registry is not None and hasattr(registry, "enabled") else {}
    machine_room: dict[str, Any] | None = None
    if bot is not None:
        try:
            from botforge.discord.machine_room import machine_room_category

            room = await machine_room_category(bot, guild)
            if room is not None:
                machine_room = {"id": int(room.id), "name": str(room.name)}
        except Exception:
            logger.warning("adm audit: the machine room read failed — best-effort", exc_info=True)
    channels = list(getattr(guild, "channels", ()) or [])
    categories = sorted(
        (c for c in channels if isinstance(c, discord.CategoryChannel)),
        key=lambda c: (int(getattr(c, "position", 0)), int(c.id)),
    )
    root_channels = sorted(
        (
            c
            for c in channels
            if not isinstance(c, discord.CategoryChannel) and getattr(c, "category_id", None) is None
        ),
        key=lambda c: (int(getattr(c, "position", 0)), int(c.id)),
    )
    roles = sorted(
        getattr(guild, "roles", ()) or (),
        key=lambda r: (-int(getattr(r, "position", 0)), int(r.id)),
    )
    return {
        "meta": {
            "source": AUDIT_SOURCE,
            "generated_at": datetime.datetime.now(datetime.UTC).isoformat(),
            "deploy_env": os.environ.get("BOTFORGE_DEPLOY_ENV", ""),
            "guild_id": int(guild.id),
            "guild_name": str(guild.name),
            "installed_mods": sorted(enabled or {}),
            "machine_room": machine_room,
        },
        "roles": [_role_entry(role) for role in roles],
        "categories": [_channel_entry(guild, cat, with_children=True) for cat in categories],
        "root_channels": [_channel_entry(guild, chan) for chan in root_channels],
    }


def adm_audit_json(audit: dict[str, Any]) -> str:
    """Serialize one audit dump (stable keys, readable, unicode-true)."""
    return json.dumps(audit, ensure_ascii=False, indent=1, sort_keys=True, default=str)


class AdmAuditButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=rf"{_NS}:adm-audit",
):
    """The console's ADM audit button — a read-only dump, no destruction.

    Rendered by the console home as a registered action
    (register_console_audit); the click re-runs the full console guard
    (bot admin, never prod, allowlist) and answers with the guild's live
    architecture as an ephemeral JSON FILE — the machine dump the ADM
    canvas consumes, zero human transcription.
    """

    def __init__(self, disabled: bool = False) -> None:
        super().__init__(
            discord.ui.Button(
                label="🔎 ADM audit",
                disabled=disabled,
                style=discord.ButtonStyle.secondary,
                custom_id=f"{_NS}:adm-audit",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item[Any],
        match: re.Match[str],
        /,
    ) -> AdmAuditButton:
        """Rebuild the item from the wire."""
        del interaction, item, match
        return cls()

    async def callback(self, interaction: discord.Interaction) -> None:
        """Guard the click, then post the audit as an ephemeral JSON file."""
        from botforge.discord.console import _guard

        if not await _guard(interaction):
            return
        guild = interaction.guild
        assert guild is not None  # noqa: S101 - guarded by the command check
        audit = await build_adm_audit(guild, interaction.client)
        payload = adm_audit_json(audit).encode("utf-8")
        file = discord.File(io.BytesIO(payload), filename=f"adm-audit-{guild.id}.json")
        await interaction.response.send_message(
            "🔎 ADM audit — the guild's live architecture (read-only).", file=file, ephemeral=True
        )


def register_console_audit() -> None:
    """Register the ADM audit console action (idempotent, global console)."""
    from botforge.discord.console import ConsoleAction, console_action, register_console_action

    if console_action("adm-audit") is not None:
        return
    register_console_action(
        ConsoleAction(
            key="adm-audit",
            item_cls=AdmAuditButton,
            build=lambda disabled: AdmAuditButton(disabled=disabled),
            description="🔎 ADM audit — dump the guild's live architecture as JSON (read-only).",
        )
    )


__all__ = [
    "AdmAuditButton",
    "adm_audit_json",
    "build_adm_audit",
    "register_console_audit",
]
