"""The bot-admin DM panel: cross-guild platform actions (core).

A bot admin is cross-guild: the platform-wide actions live in their DMs,
never in one guild's pinned panel, and are visible/clickable by nobody
else. This panel reprises the existing bot-admin surfaces and adds the
per-guild activation seam:

- **Content refresh** — re-run the vendored dataset's extraction into
  the catalog + per-locale content store (game updates: new civs/maps,
  changed unique units/tech trees).

The DM locale of the invoking admin is reused for rendering (user
settings, ``logs_service.get_user_locale``). The namespace
``admin:dm:`` is disjoint from the guild panels' namespaces, so a DM
click has exactly one dispatch path.
"""

from __future__ import annotations

import logging
import re
from typing import Any, ClassVar

import discord

from botforge.discord.bot_name import bot_display_name
from botforge.discord.ui.view_footer import add_view_footer

logger = logging.getLogger("botforge.admin_dm")

_NS = "admin:dm"



def _is_bot_admin(interaction: discord.Interaction) -> bool:
    """Whether the clicker is a BOT_ADMINS operator (the DM panel's guard)."""
    admins = getattr(getattr(interaction.client, "status_service", None), "bot_admins", ())
    return str(getattr(interaction.user, "id", "")) in tuple(admins)


async def _deny(interaction: discord.Interaction) -> None:
    """Answer a non-bot-admin click ephemerally and mark it handled."""
    try:
        await interaction.response.send_message(
            _dm_tr(interaction, await _dm_locale(interaction), "bot_admin_only"), ephemeral=True
        )
    except Exception:
        logger.warning("DM PANEL denial answer failed — best-effort", exc_info=True)


async def _dm_locale(source: Any) -> str:
    """Resolve the invoking admin's DM locale.

    Precedence: the STORED DM choice (the language picker's value),
    then the invoking Discord client's own locale, then English. The
    stored choice wins \u2014 the picker is the operator's explicit DM
    language, the client locale only seeds the first-run default.
    """
    client = source if isinstance(source, discord.Client) else getattr(source, "client", None)
    user = getattr(source, "user", None)
    # an explicit user_id wins (the boot delivery knows its recipient
    # but carries no interaction); then the interaction's clicker
    user_id = str(getattr(source, "_dm_user_id", "") or "")
    if not user_id and user is not None:
        user_id = str(getattr(user, "id", "") or "")
    logs = getattr(client, "logs_service", None)
    if logs is not None and user_id:
        try:
            stored = str(await logs.get_user_locale(user_id) or "")
            if stored in ("en", "fr"):
                return stored
        except Exception:
            logger.debug("DM stored locale read failed (user %s)", user_id, exc_info=True)
    from botforge.discord.locales import interaction_locale

    if isinstance(source, discord.Interaction):
        return interaction_locale(source)
    raw = str(getattr(user, "locale", "") or getattr(source, "locale", "") or "")
    code = raw.split("-")[0]
    return code if code in ("en", "fr") else "en"


def _dm_tr(source: Any, locale: str, key: str, **kwargs: Any) -> str:
    """Render one admin_dm key through the client's catalog (fr fallback)."""
    client = source if isinstance(source, discord.Client) else getattr(source, "client", None)
    catalog = getattr(client, "messages", None)
    if catalog is None:
        return key
    rendered = catalog.render(f"admin_dm.{key}", locale, **kwargs)
    if rendered == f"admin_dm.{key}":
        rendered = catalog.render(f"admin_dm.{key}", "fr", **kwargs)
    return str(rendered)


class _Recipient:
    """The boot delivery's locale source: a client plus a recipient id."""

    def __init__(self, client: Any, user_id: str) -> None:
        self.client = client
        self._dm_user_id = user_id


async def _access_service() -> Any | None:
    from botforge.discord.wiring import build_guild_access_service

    return build_guild_access_service()


_PANEL_CACHE: dict[str, discord.ui.LayoutView] = {}


def clear_admin_dm_panel_cache() -> None:
    """Drop the cached per-locale views (a new delivery re-renders).

    The cache only spans one delivery pass (the boot loop, one
    refresh sweep): same language, same view; the next pass rebuilds
    with the current data.
    """
    _PANEL_CACHE.clear()


async def build_admin_dm_panel(
    interaction: discord.Interaction | discord.Client,
    locale_select: discord.ui.Item[Any] | None = None,
    *,
    user_id: str = "",
) -> discord.ui.LayoutView:
    """Render the bot-admin DM menu: frozen, five openers (the home/admin charte).

    The menu never re-renders on navigation — every button opens an
    ephemeral sub-view. It carries one status line (the server count),
    servers) so the data reads at a glance, and the callers
    that mutate the data re-render it in place (same message id).
    """
    dm_locale = await _dm_locale(interaction if not user_id else _Recipient(interaction, user_id))
    # the boot delivers one menu per bot-admin: same language, same view —
    # the per-locale cache renders once and every recipient reuses it
    if dm_locale in _PANEL_CACHE:
        return _PANEL_CACHE[dm_locale]
    view = discord.ui.LayoutView(timeout=None)
    service = await _access_service()

    status_parts: list[str] = []
    servers: list[dict[str, Any]] = []
    if service is not None:
        try:
            servers = list((await service.list_all()) or [])[:20]
        except Exception:
            logger.warning("DM PANEL: servers read failed", exc_info=True)
        status_parts.append(_dm_tr(interaction, dm_locale, "menu_status", servers=len(servers)))
    else:
        status_parts.append(_dm_tr(interaction, dm_locale, "wiring_unavailable"))
    from botforge.discord.views_routing import LOCALE_LABELS

    status_parts.append(
        _dm_tr(interaction, dm_locale, "menu_current_language", current=LOCALE_LABELS.get(dm_locale, dm_locale))
    )

    view.add_item(
        discord.ui.Container(
            discord.ui.TextDisplay(
                "# \U0001f6e1️ "
                + _dm_tr(
                    interaction, dm_locale, "title",
                    bot=bot_display_name(
                        interaction
                        if isinstance(interaction, discord.Client)
                        else getattr(interaction, "client", None)
                    ),
                )
            ),
            discord.ui.TextDisplay("\n".join(status_parts)),
            accent_colour=discord.Colour(0x5865F2),
        )
    )
    row: discord.ui.ActionRow[discord.ui.LayoutView] = discord.ui.ActionRow()
    row.add_item(DmOpenButton("servers", _dm_tr(interaction, dm_locale, "menu_btn_servers")))
    row.add_item(DmOpenButton("language", _dm_tr(interaction, dm_locale, "menu_btn_language")))
    # the player-stats sync (owner 2026-12-01): aoe2lobby is gone, the
    # modal syncs every player's accounts on the picked games
    row.add_item(DmSyncStatsButton(_dm_tr(interaction, dm_locale, "menu_btn_sync")))
    view.add_item(row)
    rendered = add_view_footer(view, "panel:dm:admin")
    _PANEL_CACHE[dm_locale] = rendered
    return rendered


def _message_recipient_id(message: Any) -> str:
    """Return the DM channel's recipient id ("" when the shape is unexpected)."""
    channel = getattr(message, "channel", None)
    recipient = getattr(channel, "recipient", None)
    return str(getattr(recipient, "id", "") or "")


async def _render_dm_menu_into(message: Any, client: Any) -> None:
    """Edit one DM menu message to the current menu (best-effort)."""
    try:
        await message.edit(
            view=await build_admin_dm_panel(client, user_id=_message_recipient_id(message))
        )
    except Exception:
        logger.warning("DM PANEL: menu refresh failed — best-effort", exc_info=True)


async def refresh_user_dm_menu(client: Any, user_id: str) -> None:
    """Re-render the pinned DM menu of ONE user (their language changed).

    The tracked menus carry their channel; the recipient is resolved
    from the channel when the shape allows, the stored locale wins.
    """
    for channel_id, message in list(_ADMIN_MENU_MESSAGES.items()):
        if _message_recipient_id(message) != user_id:
            continue
        try:
            await message.edit(
                view=await build_admin_dm_panel(client, user_id=user_id)
            )
            return
        except Exception:
            logger.warning("DM menu refresh failed (channel %s) — best-effort", channel_id, exc_info=True)


async def _refresh_admin_dm_menus(client: Any, exclude_channel: int | None = None) -> None:
    """Re-render every bot-admin's pinned DM menu (best-effort).

    The boot delivery pins one menu per admin; each is registered in
    the module's store, so a data change re-renders them all — each
    in its recipient's stored language (the per-locale cache renders
    once, every same-language menu reuses the view).
    """
    clear_admin_dm_panel_cache()
    for channel_id, message in list(_ADMIN_MENU_MESSAGES.items()):
        if exclude_channel is not None and channel_id == exclude_channel:
            continue
        try:
            await message.edit(
                view=await build_admin_dm_panel(client, user_id=_message_recipient_id(message))
            )
        except Exception:
            _ADMIN_MENU_MESSAGES.pop(channel_id, None)
            logger.info("DM PANEL: menu gone (channel %s) — dropping from the store", channel_id)


_ADMIN_MENU_MESSAGES: dict[int, Any] = {}


def track_admin_menu(message: Any) -> None:
    """Track one freshly delivered DM menu message (per admin)."""
    channel = getattr(message, "channel", None)
    if message is not None and channel is not None:
        _ADMIN_MENU_MESSAGES[channel.id] = message


class DmSyncStatsModal(discord.ui.Modal):
    """The player-stats sync picker: the games, multi-selected.

    (owner 2026-12-01): one click syncs EVERY account of EVERY player
    on the picked games - the GATED pass (statuses for all, the heavy
    history fetch only where last_match moved). Every select in a
    modal rides a label (the SDK constraint) and a choice is the
    point: required, min one game.
    """

    def __init__(self, title: str, games_label: str, options: list[discord.SelectOption]) -> None:
        super().__init__(title=title[:45], timeout=None)
        self.games: discord.ui.Select[Any] = discord.ui.Select(
            placeholder=games_label[:100],
            options=options[:25],
            min_values=1,
            max_values=min(len(options[:25]), 25),
            custom_id=f"{_NS}:sync:stats:games",
        )
        # a bare select inside a modal is silently rejected by the API -
        # the Label wrapper is REQUIRED (the modal constraint)
        self.add_item(discord.ui.Label(text=games_label[:45], component=self.games))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Defer (the sync is heavy), sync every picked game, report."""
        await interaction.response.defer(ephemeral=True, thinking=True)
        dm_locale = await _dm_locale(interaction)
        registration = getattr(interaction.client, "registration_service", None)
        picked = list(self.games.values or [])
        if not picked or registration is None:
            await interaction.followup.send(_dm_tr(interaction, dm_locale, "sync_no_game"), ephemeral=True)
            return
        from botforge.discord.home import sync_player_stats

        lines: list[str] = []
        total_accounts = 0
        total_histories = 0
        for game_key in picked:
            game_key = str(game_key)
            try:
                bindings = await registration.list_bindings_for_game(game_key)
            except Exception:
                logger.warning("DM SYNC: the bindings read failed (%s)", game_key, exc_info=True)
                bindings = []
            profiles = [str(b.get("profile_id", "")) for b in bindings if str(b.get("profile_id", ""))]
            if not profiles:
                lines.append(_dm_tr(interaction, dm_locale, "sync_skipped", game=game_key))
                continue
            result = await sync_player_stats(profiles)
            if result.get("ok"):
                accounts = int(result.get("synced", 0))
                histories = int(result.get("histories", 0))
                total_accounts += accounts
                total_histories += histories
                lines.append(
                    _dm_tr(
                        interaction, dm_locale, "sync_done", game=game_key,
                        accounts=accounts, histories=histories,
                    )
                )
            else:
                # a REAL failure names its error - never the generic
                # "service absent" (the wire's own word decides)
                lines.append(
                    _dm_tr(
                        interaction,
                        dm_locale,
                        "sync_error",
                        game=game_key,
                        error=str(result.get("error", ""))[:150],
                    )
                )
        summary = _dm_tr(
            interaction, dm_locale, "sync_summary",
            accounts=total_accounts, histories=total_histories,
        )
        await interaction.followup.send(summary + "\n" + "\n".join(lines), ephemeral=True)


class DmSyncStatsButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=rf"{_NS}:sync:stats",
):
    """Open the player-stats sync modal (owner 2026-12-01).

    The DM admin's one-click safety net: aoe2lobby is gone, the modal
    syncs every player's accounts on the picked games - the gated
    rule, statuses for all, the missing matches when last_match moved.
    """

    def __init__(self, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                emoji="\U0001F504",
                style=discord.ButtonStyle.secondary,
                custom_id=f"{_NS}:sync:stats",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item[Any],
        match: re.Match[str],
        /,
    ) -> DmSyncStatsButton:
        """Rebuild from the wire (labels via the admin's DM locale)."""
        del item, match
        dm_locale = await _dm_locale(interaction)
        return cls(_dm_tr(interaction, dm_locale, "menu_btn_sync"))

    async def callback(self, interaction: discord.Interaction) -> None:
        """Guard, build the game options, open the modal."""
        if not _is_bot_admin(interaction):
            await _deny(interaction)
            return
        dm_locale = await _dm_locale(interaction)
        options = [discord.SelectOption(label="Age of Empires II", value="aoe2", default=True)]
        try:
            from botforge.discord.home import _game_select_options

            options = list(await _game_select_options())[:25] or options
        except Exception:
            logger.debug("the game options read failed - the default stands", exc_info=True)
        await interaction.response.send_modal(
            DmSyncStatsModal(
                _dm_tr(interaction, dm_locale, "sync_modal_title"),
                _dm_tr(interaction, dm_locale, "sync_games_label"),
                options,
            )
        )


class DmOpenButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=rf"{_NS}:open:(?P<section>[a-z-]+)",
):
    """One DM menu opener: opens its section's ephemeral sub-view."""

    SECTIONS = ("language", "servers")

    EMOJIS: ClassVar[dict[str, str]] = {
        "language": "\U0001F310",
        "servers": "\U0001F30D",
    }

    def __init__(self, section: str, label: str, disabled: bool = False) -> None:
        self.section = section
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                emoji=self.EMOJIS.get(section),
                style=discord.ButtonStyle.secondary,
                custom_id=f"{_NS}:open:{section}",
                disabled=disabled,
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item[Any],
        match: re.Match[str],
        /,
    ) -> DmOpenButton:
        """Rebuild from the wire (labels via the admin's DM locale)."""
        section = match.group("section")
        dm_locale = await _dm_locale(interaction)
        if section in ("sync", "sync-aoe2"):
            # the legacy sync wire (owner 2026-11-27: the sync moved into
            # the aoe2 repair's modal) - the stale button opens the
            # language modal, never a dead section
            section = "language"
        if section not in cls.SECTIONS:
            section = "language"
        labels = {
            "language": "menu_btn_language",
            "servers": "menu_btn_servers",
        }
        return cls(section, _dm_tr(interaction, dm_locale, labels[section]))

    async def callback(self, interaction: discord.Interaction) -> None:
        """Open the section's ephemeral sub-view (guarded)."""
        if not _is_bot_admin(interaction):
            await _deny(interaction)
            return
        if self.section == "language":
            from botforge.discord.views_routing import LanguageModal

            current = await _dm_locale(interaction)
            await interaction.response.send_modal(
                LanguageModal("Langue / Language", guild_scoped=False, current=current)
            )
        elif self.section == "servers":
            await _open_servers(interaction)
        else:
            await interaction.response.defer(ephemeral=True)


async def _open_servers(interaction: discord.Interaction) -> None:
    """Open the servers sub-view: the known guilds, read-only."""
    dm_locale = await _dm_locale(interaction)
    service = await _access_service()
    if service is None:
        await interaction.response.send_message(
            _dm_tr(interaction, dm_locale, "wiring_unavailable"), ephemeral=True
        )
        return
    docs = list((await service.list_all()) or [])[:20]
    view = discord.ui.LayoutView(timeout=None)
    blocks: list[Any] = [
        discord.ui.TextDisplay("# " + _dm_tr(interaction, dm_locale, "servers_title")),
    ]
    client = interaction.client
    for doc in docs:
        guild = client.get_guild(int(doc.get("guild_id") or 0))
        name = guild.name if guild is not None else _dm_tr(interaction, dm_locale, "unknown_server")
        blocks.append(
            discord.ui.TextDisplay(
                _dm_tr(
                    interaction,
                    dm_locale,
                    "servers_line",
                    name=name,
                    guild_id=doc.get("guild_id"),
                )
            )
        )
    view.add_item(discord.ui.Container(*blocks, accent_colour=discord.Colour(0x5865F2)))
    await interaction.response.send_message(view=add_view_footer(view, "panel:dm:servers"), ephemeral=True)


def register_admin_dm_items(bot: discord.Client) -> None:
    """Register the DM panel's persistent dynamic items."""
    bot.add_dynamic_items(DmOpenButton)
    bot.add_dynamic_items(DmSyncStatsButton)
