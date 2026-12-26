"""adm-audit-v2 — the ADM's machine dump of the guild's live architecture.

The ADM (Drasah's simulator canvas) never invents: every salon, role
and gate it renders must come from a machine-readable dump of the
DEPLOYED Discord — zero human transcription. This module produces that
dump: roles (real order, colors), categories with their children (real
positions), per-target overwrites (the gates), the installed mods, the
machine room, and the CONTENT — pinned and history messages, embeds,
components, reactions, attachments (URLs) and forum tags. READ-ONLY by
construction: no edit, no set_permissions, no delete. Two entry points
share it — the console button (a registered console action) and the
headless CLI (botforge.cli.console_ops adm-audit).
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

AUDIT_SOURCE = "adm-audit-v2"

# The dump's self-describing usage block: it travels in meta (so in EVERY
# part of a split dump) and tells any receiving AI what this file IS and
# what to do with it — the dump must be consumable alone, with zero
# human context around the upload.
AUDIT_USAGE: dict[str, Any] = {
    "purpose": (
        "Read-only machine dump of a live Discord guild, produced by one"
        " click of the ADM audit console button. Intended use: feed this"
        " JSON to an AI or renderer to reconstruct a faithful simulation"
        " (a mirror) of the guild — structure, roles, visibility gates,"
        " pinned and history content — with zero human transcription."
    ),
    "how_to_read": [
        (
            "meta carries identity: guild id/name/icon/banner, deploy"
            " env, installed mods, machine room, server emojis."
        ),
        (
            "roles[] lists the roles in their real order with colors and"
            " permissions — the palette of the simulation's viewers."
        ),
        (
            "categories[] and root_channels[] mirror the sidebar: same"
            " order, each category listing its child channels in"
            " position order; root_channels live outside any category."
        ),
        (
            "Visibility: each channel's overwrites list per-target gates"
            " (kind/name/id + view/send/read_history flags, null ="
            " inherit) layered over role permissions — a viewer sees a"
            " channel only when the resolution grants view_channel."
        ),
        (
            "Content: per channel, messages is the full readable history"
            " (author, text, embeds, full component trees with their"
            " texts, images, labels and states, reactions, attachments"
            " as URLs), pinned flags mark pinned panels, forums add"
            " tags and threads."
        ),
        (
            "Split dumps: when the whole dump exceeds Discord's upload"
            " limit it is split into several files numbered by"
            " meta.part/meta.of — merge categories and root_channels"
            " across parts; a channel split mid-history repeats with"
            " messages_chunk [index, total]: concatenate its messages"
            " in chunk order."
        ),
        (
            "Read-only by construction: producing this dump mutated"
            " nothing on the server."
        ),
    ],
}

_NS = "console"

# Discord caps one upload at 8 MB — the dump splits into parts under
# this limit and NEVER truncates silently (spec: one click, the whole
# guild, several files if needed).
_PART_MAX_BYTES = 7_500_000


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


def _iso(moment: Any) -> str:
    """ISO-format one datetime (empty string when absent)."""
    return moment.isoformat() if moment is not None else ""


def _component_type(component: Any) -> str:
    """Return one component's readable type (declared first, class last)."""
    declared = getattr(component, "type", None)
    if isinstance(declared, str):
        return declared
    enum_name = getattr(declared, "name", None)
    if isinstance(enum_name, str):
        return enum_name
    return type(component).__name__


def _component_item_entry(item: Any) -> dict[str, Any]:
    """Serialize one component's interactive fields (label, emoji, options)."""
    entry: dict[str, Any] = {}
    label = getattr(item, "label", None)
    if label:
        entry["label"] = str(label)
    emoji = getattr(item, "emoji", None)
    if emoji is not None:
        entry["emoji"] = str(emoji)
    if getattr(item, "disabled", False):
        entry["disabled"] = True
    custom_id = getattr(item, "custom_id", None)
    if custom_id:
        entry["custom_id"] = str(custom_id)
    placeholder = getattr(item, "placeholder", None)
    if placeholder:
        entry["placeholder"] = str(placeholder)
    options = getattr(item, "options", None)
    if options:
        entry["options"] = [
            {
                "label": str(getattr(option, "label", "")),
                "value": str(getattr(option, "value", "")),
                "description": str(getattr(option, "description", "") or ""),
            }
            for option in options
        ]
    return entry


def _media_entry(media: Any) -> dict[str, Any]:
    """Serialize one media reference (the URL above all)."""
    out: dict[str, Any] = {}
    url = getattr(media, "url", None)
    if url:
        out["url"] = str(url)
    return out


def _component_entry(component: Any) -> dict[str, Any]:
    """Serialize one component tree node (rows, containers, layouts)."""
    entry: dict[str, Any] = {"type": _component_type(component)}
    entry.update(_component_item_entry(component))
    content = getattr(component, "content", None)
    if content:
        entry["content"] = str(content)
    accent = getattr(component, "accent_color", None)
    if accent is not None:
        entry["accent_color"] = int(accent)
    children = getattr(component, "children", None)
    if children is not None:
        entry["items"] = [_component_entry(child) for child in children]
    else:
        gallery = getattr(component, "items", None)
        if gallery and not entry.get("options"):
            entry["items"] = [_component_entry(item) for item in gallery]
    accessory = getattr(component, "accessory", None)
    if accessory is not None and not isinstance(accessory, (str, int)):
        entry["accessory"] = _component_entry(accessory)
    media = getattr(component, "media", None)
    if media is not None:
        entry["media"] = _media_entry(media)
    return entry


def _embed_entry(embed: Any) -> dict[str, Any]:
    """Serialize one embed (title, description, fields, images)."""
    entry: dict[str, Any] = {"type": type(embed).__name__}
    for key in ("title", "description", "url"):
        value = getattr(embed, key, None)
        if value:
            entry[key] = str(value)
    colour = getattr(embed, "colour", None) or getattr(embed, "color", None)
    if colour is not None:
        entry["colour"] = str(colour)
    author = getattr(embed, "author", None)
    if author is not None and getattr(author, "name", None):
        entry["author"] = {
            "name": str(author.name),
            "url": str(getattr(author, "url", "") or ""),
        }
    fields = getattr(embed, "fields", None)
    if fields:
        entry["fields"] = [
            {
                "name": str(getattr(field, "name", "")),
                "value": str(getattr(field, "value", "")),
                "inline": bool(getattr(field, "inline", False)),
            }
            for field in fields
        ]
    footer = getattr(embed, "footer", None)
    if footer is not None and getattr(footer, "text", None):
        entry["footer"] = {"text": str(footer.text)}
    image = getattr(embed, "image", None)
    if image is not None and getattr(image, "url", None):
        entry["image"] = str(image.url)
    thumbnail = getattr(embed, "thumbnail", None)
    if thumbnail is not None and getattr(thumbnail, "url", None):
        entry["thumbnail"] = str(thumbnail.url)
    return entry


def _attachment_entry(attachment: Any) -> dict[str, Any]:
    """Serialize one attachment: filename + URL (never the bytes)."""
    return {
        "filename": str(getattr(attachment, "filename", "")),
        "url": str(getattr(attachment, "url", "") or ""),
    }


def _author_entry(author: Any) -> dict[str, Any]:
    """Serialize one message author (id, name, bot flag)."""
    if author is None:
        return {"id": 0, "name": "", "bot": False}
    return {"id": int(author.id), "name": str(author), "bot": bool(getattr(author, "bot", False))}


def _message_entry(message: Any) -> dict[str, Any]:
    """Serialize one message: content, embeds, components, reactions."""
    entry: dict[str, Any] = {
        "id": int(message.id),
        "author": _author_entry(getattr(message, "author", None)),
        "created_at": _iso(getattr(message, "created_at", None)),
        "pinned": bool(getattr(message, "pinned", False)),
        "content": str(getattr(message, "content", "") or ""),
        "type": str(getattr(message, "type", "")),
    }
    edited_at = getattr(message, "edited_at", None)
    if edited_at is not None:
        entry["edited_at"] = _iso(edited_at)
    embeds = getattr(message, "embeds", None)
    if embeds:
        entry["embeds"] = [_embed_entry(embed) for embed in embeds]
    components = getattr(message, "components", None)
    if components:
        entry["components"] = [_component_entry(component) for component in components]
    attachments = getattr(message, "attachments", None)
    if attachments:
        entry["attachments"] = [_attachment_entry(attachment) for attachment in attachments]
    reactions = getattr(message, "reactions", None)
    if reactions:
        entry["reactions"] = [
            {"emoji": str(getattr(reaction, "emoji", "")), "count": int(reaction.count)}
            for reaction in reactions
        ]
    return entry


async def _channel_history(channel: Any) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Read a channel's whole history (None when it has no history)."""
    history = getattr(channel, "history", None)
    if history is None:
        return None, None
    messages: list[dict[str, Any]] = []
    try:
        async for message in history(limit=None, oldest_first=True):
            messages.append(_message_entry(message))
    except Exception as exc:
        logger.warning("adm audit: the history read failed for %s (%s) — best-effort", channel, exc)
        return messages, str(exc)
    return messages, None


def _channel_tags(channel: Any) -> list[dict[str, Any]] | None:
    """Read a forum's available tags (None when there are none)."""
    tags = getattr(channel, "available_tags", None)
    if not tags:
        return None
    return [
        {
            "id": int(tag.id),
            "name": str(getattr(tag, "name", "")),
            "emoji": str(getattr(tag, "emoji", "") or ""),
        }
        for tag in list(tags)
    ]


async def _channel_threads(guild: discord.Guild, channel: Any) -> list[dict[str, Any]]:
    """Dump a forum's posts (active then archived), best-effort."""
    posts: list[dict[str, Any]] = []
    seen: set[int] = set()

    async def _dump_thread(thread: Any) -> None:
        """Dump one post (id-deduped)."""
        if int(thread.id) in seen:
            return
        seen.add(int(thread.id))
        post = await _channel_entry(guild, thread, with_content=True)
        post["thread_meta"] = {
            "archived": bool(getattr(thread, "archived", False)),
            "locked": bool(getattr(thread, "locked", False)),
            "owner_id": int(getattr(thread, "owner_id", 0) or 0),
        }
        posts.append(post)

    threads = getattr(channel, "threads", None)
    if threads:
        try:
            for thread in list(threads):
                await _dump_thread(thread)
        except Exception as exc:
            logger.warning(
                "adm audit: the threads read failed for %s (%s) — best-effort", channel, exc
            )
    archived_threads = getattr(channel, "archived_threads", None)
    if archived_threads is not None:
        try:
            async for thread in archived_threads():
                await _dump_thread(thread)
        except Exception as exc:
            logger.warning(
                "adm audit: the archived threads read failed for %s (%s) — best-effort",
                channel,
                exc,
            )
    return posts


async def _channel_content(guild: discord.Guild, channel: Any) -> dict[str, Any]:
    """Dump one channel's content: history, forum tags and forum posts."""
    content: dict[str, Any] = {}
    messages, error = await _channel_history(channel)
    if messages is not None:
        content["messages"] = messages
    if error is not None:
        content["messages_error"] = error
    try:
        tags = _channel_tags(channel)
    except Exception as exc:
        logger.warning("adm audit: the tags read failed for %s (%s) — best-effort", channel, exc)
        tags = None
    if tags is not None:
        content["tags"] = tags
    posts = await _channel_threads(guild, channel)
    if posts:
        content["threads"] = posts
    return content

async def _channel_entry(
    guild: discord.Guild,
    channel: Any,
    *,
    with_children: bool = False,
    with_content: bool = False,
) -> dict[str, Any]:
    """Dump one channel: id, name, type, real order, gates (and content)."""
    entry: dict[str, Any] = {
        "id": int(channel.id),
        "name": str(channel.name),
        "type": str(getattr(channel, "type", "")),
        "position": int(getattr(channel, "position", 0)),
        "topic": str(getattr(channel, "topic", "") or ""),
        "nsfw": bool(getattr(channel, "nsfw", False)),
        "description": str(getattr(channel, "description", "") or ""),
        "overwrites": _channel_overwrites(guild, channel),
    }
    if with_content:
        entry.update(await _channel_content(guild, channel))
    if with_children:
        children = sorted(
            getattr(channel, "channels", ()) or (),
            key=lambda child: (int(getattr(child, "position", 0)), int(child.id)),
        )
        entry["channels"] = [
            await _channel_entry(guild, child, with_content=True) for child in children
        ]
    return entry


def _role_entry(role: Any) -> dict[str, Any]:
    """Dump one role: id, name, real order, flags, color, permissions."""
    permissions = getattr(role, "permissions", None)
    return {
        "id": int(role.id),
        "name": str(role.name),
        "position": int(getattr(role, "position", 0)),
        "managed": bool(getattr(role, "managed", False)),
        "hoist": bool(getattr(role, "hoist", False)),
        "color": str(getattr(role, "color", "") or ""),
        "permissions": int(getattr(permissions, "value", 0)),
    }


async def build_adm_audit(
    guild: discord.Guild, bot: discord.Client | None = None, with_content: bool = True
) -> dict[str, Any]:
    """Dump the guild's live architecture — strictly read-only.

    Everything the ADM canvas renders comes from here: the machine
    room, the installed mods, the roles in their real order, the
    categories and channels in their real positions, and every gate
    (per-target overwrites). No write ever happens — a second call
    returns the same guild unchanged.

    ``with_content=False`` produces the structure-only dump (the
    gates, no message history) — the machine-readable eyes for the
    agents.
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
            "usage": AUDIT_USAGE,
            "generated_at": datetime.datetime.now(datetime.UTC).isoformat(),
            "deploy_env": os.environ.get("BOTFORGE_DEPLOY_ENV", ""),
            "guild_id": int(guild.id),
            "guild_name": str(guild.name),
            "guild_icon": str(getattr(guild, "icon", "") or ""),
            "guild_banner": str(getattr(guild, "banner", "") or ""),
            "installed_mods": sorted(enabled or {}),
            "machine_room": machine_room,
            "emojis": [
                {
                    "id": int(getattr(emoji, "id", 0) or 0),
                    "name": str(getattr(emoji, "name", "")),
                    "url": str(getattr(emoji, "url", "") or ""),
                }
                for emoji in (getattr(guild, "emojis", None) or ())
            ],
        },
        "roles": [_role_entry(role) for role in roles],
        "categories": [
            await _channel_entry(guild, cat, with_children=True, with_content=with_content)
            for cat in categories
        ],
        "root_channels": [
            await _channel_entry(guild, chan, with_content=with_content) for chan in root_channels
        ],
    }


def adm_audit_json(audit: dict[str, Any]) -> str:
    """Serialize one audit dump (stable keys, readable, unicode-true)."""
    return json.dumps(audit, ensure_ascii=False, indent=1, sort_keys=True, default=str)


def _part_meta(meta: dict[str, Any], index: int, total: int) -> dict[str, Any]:
    """Copy the dump's meta, stamped with this part's position."""
    part_meta = dict(meta)
    part_meta["part"] = index
    part_meta["of"] = total
    return part_meta


def _with(part: dict[str, Any], key: str, unit: dict[str, Any]) -> dict[str, Any]:
    """Return one candidate part: the current part plus one more unit."""
    candidate = dict(part)
    candidate[key] = [*(part.get(key) or []), unit]
    return candidate


def _part_size(part: dict[str, Any]) -> int:
    """Return the serialized size of one candidate part."""
    return len(adm_audit_json(part).encode("utf-8"))


def _split_channel_messages(
    channel: dict[str, Any], limit: int, probe: Any
) -> list[dict[str, Any]]:
    """Split one oversized channel: its messages packed into chunks."""
    messages = list(channel.get("messages") or [])
    if not messages:
        return [channel]
    base = {key: value for key, value in channel.items() if key != "messages"}
    chunks: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for message in messages:
        if current:
            trial = {**base, "messages": [*current, message]}
            trial["messages_chunk"] = [999999, 999999]
            if probe(trial) > limit:
                chunks.append(current)
                current = []
        current.append(message)
    if current:
        chunks.append(current)
    return [
        {**base, "messages": chunk, "messages_chunk": [index, len(chunks)]}
        for index, chunk in enumerate(chunks, start=1)
    ]


def _probe(head: dict[str, Any], category: dict[str, Any] | None) -> Any:
    """Measure one channel chunk nested in its final part position."""

    def measure(chunk: dict[str, Any]) -> int:
        """Size the chunk alone under the active head (over-estimate)."""
        if category is None:
            return _part_size({**head, "categories": [], "root_channels": [chunk]})
        return _part_size(
            {**head, "categories": [{**category, "channels": [chunk]}], "root_channels": []}
        )

    return measure


def _split_unit(
    key: str, unit: dict[str, Any], limit: int, head: dict[str, Any]
) -> list[tuple[str, dict[str, Any]]]:
    """Split one oversized unit into single-part-sized units (never truncate)."""
    if key == "root_channels":
        probe = _probe(head, category=None)
        return [(key, part) for part in _split_channel_messages(unit, limit, probe)]
    shell = {k: value for k, value in unit.items() if k != "channels"}
    probe = _probe(head, category=shell)

    def _shell_size(channels: list[dict[str, Any]]) -> int:
        """Size one category shell (and its channels) alone under the head."""
        return _part_size(
            {**head, "categories": [{**shell, "channels": channels}], "root_channels": []}
        )

    split_children: list[dict[str, Any]] = []
    for child in unit.get("channels") or []:
        split_children.extend(_split_channel_messages(child, limit, probe))
    chunks: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for child in split_children:
        if current and _shell_size([*current, child]) > limit:
            chunks.append(current)
            current = []
        current.append(child)
    if current:
        chunks.append(current)
    if not chunks:
        return [(key, unit)]
    return [(key, {**shell, "channels": chunk}) for chunk in chunks]


def _pack_units(
    units: list[tuple[str, dict[str, Any]]], head_first: dict[str, Any], head_later: dict[str, Any]
) -> list[dict[str, Any]]:
    """Pack units greedily into raw bodies; split the oversized ones."""
    raw: list[dict[str, Any]] = []
    head = head_first
    current: dict[str, Any] = {"categories": [], "root_channels": []}

    def _measure(body: dict[str, Any]) -> int:
        """Size one candidate body under the active head."""
        return _part_size({**head, **body})

    def _flush() -> None:
        """Close the current body and open a fresh one."""
        nonlocal current, head
        if current["categories"] or current["root_channels"]:
            raw.append(current)
        current = {"categories": [], "root_channels": []}
        head = head_later

    for key, unit in units:
        candidates = [(key, unit)]
        if _measure(_with({"categories": [], "root_channels": []}, key, unit)) > _PART_MAX_BYTES:
            candidates = _split_unit(key, unit, _PART_MAX_BYTES, head)
        for sub_key, sub_unit in candidates:
            candidate = _with(current, sub_key, sub_unit)
            if _measure(candidate) <= _PART_MAX_BYTES:
                current = candidate
            else:
                _flush()
                current = _with(current, sub_key, sub_unit)
    _flush()
    return raw


def _audit_parts(audit: dict[str, Any]) -> list[dict[str, Any]]:
    """Split one dump under the upload limit; every part stays valid JSON."""
    meta = dict(audit.get("meta") or {})
    categories = list(audit.get("categories") or [])
    roots = list(audit.get("root_channels") or [])
    if not categories and not roots:
        return [dict(audit, meta=_part_meta(meta, 1, 1))]
    units: list[tuple[str, dict[str, Any]]] = [("categories", unit) for unit in categories]
    units.extend(("root_channels", unit) for unit in roots)
    head_later: dict[str, Any] = {"meta": _part_meta(meta, 999999, 999999)}
    head_first = dict(head_later, roles=audit.get("roles") or [])
    if audit.get("emojis") is not None:
        head_first["emojis"] = audit["emojis"]
    raw = _pack_units(units, head_first, head_later)
    total = len(raw)
    out: list[dict[str, Any]] = []
    for index, part in enumerate(raw, start=1):
        entry: dict[str, Any] = {"meta": _part_meta(meta, index, total)}
        if index == 1:
            entry["roles"] = audit.get("roles") or []
            if audit.get("emojis") is not None:
                entry["emojis"] = audit["emojis"]
        entry.update(part)
        out.append(entry)
    return out

def _part_filename(guild_id: int, index: int, total: int) -> str:
    """One part's filename: the v1 name alone, or part-stamped when split."""
    if total == 1:
        return f"adm-audit-{guild_id}.json"
    return f"adm-audit-{guild_id}-{index}of{total}.json"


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
        await interaction.response.defer(ephemeral=True)
        audit = await build_adm_audit(guild, interaction.client)
        parts = _audit_parts(audit)
        files = [
            discord.File(
                io.BytesIO(adm_audit_json(part).encode("utf-8")),
                filename=_part_filename(guild.id, index, len(parts)),
            )
            for index, part in enumerate(parts, start=1)
        ]
        await interaction.followup.send(
            "🔎 ADM audit — the guild's live architecture (read-only).",
            files=files,
            ephemeral=True,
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
