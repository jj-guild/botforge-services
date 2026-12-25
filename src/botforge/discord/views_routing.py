"""The view routing: declared view ids -> the handlers that open them.

Two wire conventions across every menu, both driven by the
registry (``config/views.yaml``):

- ``view:open:<view id>`` — navigation: the router opens the wired
  handler (ephemeral); an undeclared id answers with the
  unknown-view reply, never a silent failure;
- ``view:act:<view id>:<action id>`` — behavior: the router runs the
  action handler wired at boot (``wire_action``); an unwired action
  answers with the not-wired reply (and renders disabled).

Adding a view or an action means declaring it in the YAML and wiring
its handler — the menus pick both up mechanically.

Adding a view means: declaring it (``views_declared``), documenting
it (docs/DEVELOPMENT/VIEWS.md), and wiring its handler here — the
menus pick it up mechanically.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any

import discord

from botforge.discord.views_registry import get_view

logger = logging.getLogger("botforge.discord.views_routing")

ROUTER_NS = "view:open"
BUTTON_TEMPLATE = re.compile(rf"{ROUTER_NS}:(?P<view_id>[a-z0-9:_-]+)")

Handler = Callable[[discord.Interaction], Awaitable[None]]


async def open_declared_view(interaction: discord.Interaction, view_id: str) -> None:
    """Open a declared view by id (ephemeral), unknown ids answered.

    A wired panel runs its handler; a menu (no handler — menus only
    navigate) builds from the registry and answers directly. Only
    an id that is neither wired nor declared answers "unknown view".
    """
    handler = _HANDLERS.get(view_id)
    if handler is not None:
        await handler(interaction)
        return
    if get_view(view_id) is not None:
        guild_id = str(interaction.guild_id) if interaction.guild_id else ""
        builder = build_declared_menu(interaction.client, view_id)
        await interaction.response.defer(ephemeral=True, thinking=False)
        await interaction.followup.send(view=await builder(guild_id), ephemeral=True)
        return
    from botforge.discord.commands_i18n import reply

    await interaction.response.send_message(await reply(interaction, "unknown_view"), ephemeral=True)


def wire_view(view_id: str, handler: Handler) -> None:
    """Wire one declared view's handler (idempotent, last wins)."""
    _HANDLERS[view_id] = handler


def wired_views() -> tuple[str, ...]:
    """Return the wired view ids (diagnostics, tests)."""
    return tuple(sorted(_HANDLERS))


_HANDLERS: dict[str, Handler] = {}
_ACTION_HANDLERS: dict[str, Handler] = {}
ACT_NAMESPACE = "view:act"


def wire_action(view_id: str, action_id: str, handler: Handler) -> None:
    """Wire one declared action's handler (idempotent, last wins)."""
    _ACTION_HANDLERS[f"{view_id}:{action_id}"] = handler


def wired_actions() -> tuple[str, ...]:
    """Return the wired action keys (diagnostics, tests)."""
    return tuple(sorted(_ACTION_HANDLERS))


def action_is_wired(view_id: str, action_id: str) -> bool:
    """Whether a declared action has a handler."""
    return f"{view_id}:{action_id}" in _ACTION_HANDLERS


async def run_declared_action(interaction: discord.Interaction, view_id: str, action_id: str) -> None:
    """Run a declared action's handler; unwired actions answered."""
    handler = _ACTION_HANDLERS.get(f"{view_id}:{action_id}")
    if handler is None:
        from botforge.discord.commands_i18n import reply

        await interaction.response.send_message(
            await reply(interaction, "not_configured"), ephemeral=True
        )
        return
    await handler(interaction)


class ActionButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=rf"{ACT_NAMESPACE}:(?P<view_id>[a-z0-9:_-]+):(?P<action_id>[a-z0-9_-]+)",
):
    """One declared action button: runs its wired handler at click time.

    An action declared but not wired renders disabled (never dead):
    the builder checks ``action_is_wired`` before enabling it.
    """

    def __init__(self, view_id: str, action_id: str, label: str, emoji: str = "", disabled: bool = False) -> None:
        super().__init__(
            discord.ui.Button(
                custom_id=f"{ACT_NAMESPACE}:{view_id}:{action_id}"[:100],
                label=label,
                emoji=discord.PartialEmoji.from_str(emoji) if emoji else None,
                style=discord.ButtonStyle.secondary,
                disabled=disabled,
            )
        )
        self.view_id = view_id
        self.action_id = action_id

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item[Any],
        match: re.Match[str],
        /,
    ) -> ActionButton:
        """Rebuild the action button from the wire."""
        del interaction
        button = item if isinstance(item, discord.ui.Button) else None
        label = (button.label if button is not None else None) or "?"
        emoji = button.emoji.name if button is not None and isinstance(button.emoji, discord.PartialEmoji) else ""
        return cls(match["view_id"], match["action_id"], label, emoji)

    async def callback(self, interaction: discord.Interaction) -> None:
        """Run the declared action (guarded actions guard themselves)."""
        await run_declared_action(interaction, self.view_id, self.action_id)


class ViewOpenButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=rf"{ROUTER_NS}:(?P<view_id>[a-z0-9:_-]+)",
):
    """One menu button: opens its declared target view at click time.

    Admin targets render with the padlock emoji and the most discreet
    style Discord offers (secondary, same as every menu button — the
    padlock alone carries the admin marker).
    """

    def __init__(self, view_id: str, label: str, emoji: str = "", disabled: bool = False) -> None:
        from botforge.discord.views_registry import ADMIN_EMOJI

        super().__init__(
            discord.ui.Button(
                custom_id=f"{ROUTER_NS}:{view_id}"[:100],
                label=label,
                emoji=discord.PartialEmoji.from_str(emoji) if emoji else None,
                style=discord.ButtonStyle.secondary,
                disabled=disabled,
            )
        )
        self.view_id = view_id
        self._admin_emoji = ADMIN_EMOJI

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item[Any],
        match: re.Match[str],
        /,
    ) -> ViewOpenButton:
        """Rebuild the button from the wire (label kept from the item)."""
        del interaction
        button = item if isinstance(item, discord.ui.Button) else None
        label = (button.label if button is not None else None) or "?"
        emoji = button.emoji.name if button is not None and isinstance(button.emoji, discord.PartialEmoji) else ""
        return cls(match["view_id"], label, emoji)

    async def callback(self, interaction: discord.Interaction) -> None:
        """Open the declared target view (guarded views guard themselves)."""
        await open_declared_view(interaction, self.view_id)


def register_view_router(bot: discord.Client) -> None:
    """Register the router's DynamicItems (every startup)."""
    bot.add_dynamic_items(ViewOpenButton)
    bot.add_dynamic_items(ActionButton)


def ensure_router_items(bot: discord.Client) -> None:
    """Re-register the router's DynamicItems (the self-healing re-arm).

    discord.py keeps every DynamicItem class in one global
    pattern-keyed store, and a view-lifecycle event can silently
    drop a pattern from it. Once the router's ``view:open`` pattern
    is gone every navigation click dies in silence: no dispatch,
    no error, only the dead letter's misleading expiry note (the
    2026-12-22 report: five orphan ``view:open`` clicks, the
    ``view:act`` buttons alive beside them). The factory calls this
    on every interaction, idempotently (two dict writes): a dropped
    pattern disarms the router for at most one click.
    """
    bot.add_dynamic_items(ViewOpenButton)
    bot.add_dynamic_items(ActionButton)


LOCALE_LABELS = {"en": "\U0001F1EC\U0001F1E7 English", "fr": "\U0001F1EB\U0001F1F7 Fran\u00e7ais"}


async def _submit_language_guard(guild_scoped: bool, interaction: discord.Interaction) -> bool:
    """Answer whether the submit may write the locale (the 2026-12-22 report).

    The guild's language is an operator setting: the panel's persistent
    button outlived its guarded menu on old messages, so the submit
    guards its own write - the click-time guard is the first door, this
    is the write's door. The DM scope stays the user's own choice and
    always passes.
    """
    if not (guild_scoped and interaction.guild_id):
        return True
    from botforge.discord.guards import localized_denied, require_admin

    client = interaction.client
    admins = tuple(
        getattr(getattr(client, "status_service", None), "bot_admins", ()) or ()
    )
    return await require_admin(
        interaction,
        admins,
        getattr(client, "roles_service", None),
        denied_message=await localized_denied(interaction),
    )


class LanguageModal(discord.ui.Modal):
    """The language picker modal (guild or DM scope).

    One labelled select, applied on submit: the stored choice wins
    over every Discord signal (a non-Community server has no language
    setting at all), the pins refresh in the chosen language.
    """

    def _selected_value(self) -> str:
        """Read the picker's first select's chosen value (empty when none rides)."""
        for item in self.walk_children():
            select = getattr(item, "item", None) or item
            if isinstance(select, discord.ui.Select):
                return str(select.values[0]) if select.values else ""
        return ""

    def __init__(self, title: str, guild_scoped: bool, current: str = "") -> None:
        super().__init__(title=title[:45], timeout=None)
        self.guild_scoped = guild_scoped
        options = [
            discord.SelectOption(label=label, value=code, default=code == current)
            for code, label in LOCALE_LABELS.items()
        ]
        placeholder = LOCALE_LABELS.get(current) or next(iter(LOCALE_LABELS.values()))
        self._select: discord.ui.Select[Any] = discord.ui.Select(
            custom_id=f"{ACT_NAMESPACE}:language-select",
            options=options,
            placeholder=placeholder,
        )
        self.add_item(discord.ui.Label(text=placeholder, component=self._select))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Persist the choice, refresh, confirm."""
        # the 2026-12-22 report: the guild write is an operator
        # setting - the submit rides its own door (the click-time
        # guard is the first); the DM scope stays the user's own
        # choice and passes
        if not await _submit_language_guard(self.guild_scoped, interaction):
            return
        from botforge.discord.commands_i18n import reply

        value = self._selected_value()
        if not value:
            await interaction.response.defer(ephemeral=True)
            return
        logs = getattr(interaction.client, "logs_service", None)
        if logs is None:
            await interaction.response.send_message(
                await reply(interaction, "not_configured"), ephemeral=True
            )
            return
        try:
            if self.guild_scoped and interaction.guild_id:
                await logs.set_locale(
                    str(interaction.guild_id), value, by=str(interaction.user.id)
                )
            else:
                await logs.set_user_locale(str(interaction.user.id), value)
        except Exception:
            import logging

            logging.getLogger("botforge.views").warning(
                "language set failed", exc_info=True
            )
            await interaction.response.defer(ephemeral=True)
            return
        # Ack FIRST: the pin refresh is a slow cascade (provisioning reads),
        # and an exception inside it must never eat the modal's answer
        # (the 2026-10-20 Unknown interaction: the refresh crashed on a
        # category channel, the ack never landed).
        # the confirmation renders in the NEWLY CHOSEN language (a DM
        # user switching to English must read "Language updated.", not
        # the previous locale's wording)
        from botforge.core.services.i18n import MessageCatalog

        catalog = getattr(interaction.client, "messages", None) or MessageCatalog("config")
        key = "replies.admin_replies.language_changed"
        rendered = catalog.render(key, value)
        if rendered == key:
            rendered = catalog.render("admin_replies.language_changed", value)
        await interaction.response.send_message(rendered, ephemeral=True)
        if self.guild_scoped and interaction.guild_id:
            await _rerender_guild_surfaces(interaction)
        if not self.guild_scoped:
            await _rerender_dm_menu(interaction)


__all__ = [
    "ACT_NAMESPACE",
    "BUTTON_TEMPLATE",
    "ActionButton",
    "ViewOpenButton",
    "action_is_wired",
    "ensure_router_items",
    "open_declared_view",
    "register_view_router",
    "run_declared_action",
    "wire_action",
    "wire_view",
    "wired_actions",
    "wired_views",
]




async def _rerender_dm_menu(interaction: discord.Interaction) -> None:
    """Re-render the user's pinned admin DM menu (their language changed)."""
    import logging

    try:
        from botforge.discord.admin_dm_panel import refresh_user_dm_menu

        await refresh_user_dm_menu(interaction.client, str(interaction.user.id))
    except Exception:
        logging.getLogger("botforge.views").warning(
            "DM menu refresh after language change failed — best-effort", exc_info=True
        )


async def _rerender_guild_surfaces(interaction: discord.Interaction) -> None:
    """Re-render the guild's pins and forums after a language change.

    The pins re-read their labels and the posts their per-locale
    content — best-effort, the answer already landed.
    """
    import logging

    from botforge.discord.pinned_views import refresh_registered_pins

    guild_id = str(interaction.guild_id)
    try:
        await refresh_registered_pins(guild_id)
    except Exception:
        logging.getLogger("botforge.views").warning(
            "pin refresh after language change failed — best-effort", exc_info=True
        )
    try:
        from botforge.core.services.entity_forum import forget_layout_renders
        from botforge.discord.scope_surfaces import run_scope_syncs

        forget_layout_renders()
        await run_scope_syncs(guild_id, interaction.client, "games")
    except Exception:
        logging.getLogger("botforge.views").warning(
            "forum re-render after language change failed — best-effort", exc_info=True
        )

async def _stored_locale(bot: Any, guild_id: str) -> str:
    """Resolve the guild's stored language (the picker's value)."""
    logs = getattr(bot, "logs_service", None)
    if logs is not None and guild_id:
        try:
            stored = str(await logs.get_locale(guild_id) or "")
            if stored in ("en", "fr"):
                return LOCALE_LABELS.get(stored, stored)
        except Exception:
            return "?"
    from botforge.discord.locales import guild_locale_by_id

    return LOCALE_LABELS.get(guild_locale_by_id(bot, guild_id), "?")


def _tr_line(catalog: Any, key: str, locale: str, current: str) -> str:
    """Render the current-language line (en fallback, raw fallback)."""
    rendered = str(catalog.render(key, locale, current=current))
    if rendered == key:
        rendered = str(catalog.render(key, "en", current=current))
    if rendered == key:
        rendered = f"**Language:** {current}"
    return rendered


def menu_buttons(decl: Any, catalog: Any, locale: str) -> list[discord.ui.Button[Any]]:
    """Build a declared view's buttons (labels i18n, admin/sync emojis).

    A menu button opens another view (``view:open:<target>``); a sync
    button carries the ensure custom id; an action button (a menu's
    declared action, e.g. "add a map") is not routable and therefore
    disabled unless its real handler wired it — kept here for the
    layout so the doc's menus render exactly as declared.
    """
    from botforge.discord.views_registry import default_button_emoji

    out: list[discord.ui.Button[Any]] = []
    for button in decl.buttons:
        emoji = button.emoji or default_button_emoji(button)
        item: Any
        if button.target:
            item = ViewOpenButton(button.target, _label(catalog, button.label_key, locale), emoji, button.disabled)
        elif button.sync:
            import re as _re

            # a MOD admin menu's repair button provisions the MOD's own
            # folder (mod/<name>: its declared channels + roles), not the
            # platform's mods scope
            _mod_admin = _re.match(r"^menu:mod:(?P<name>[a-z0-9_-]+):admin$", decl.id)
            if _mod_admin:
                from botforge.discord.mods_forum import ModRepairButton

                item = ModRepairButton(
                    _mod_admin["name"],
                    _label(catalog, button.label_key, locale) or "Repair channels & roles",
                )
                out.append(item)
                continue
            from botforge.discord.admin_tree import TreeEnsureButton

            # the sync re-provisions the declared tree scope (the folder),
            # never the pin channel — the pin scope ends with "/admin" or
            # "/general", which the tree does not declare
            scope = decl.scope.rsplit("/", 1)[0] if decl.scope and "/" in decl.scope else (decl.scope or "bot")
            # the bot menu also owns the guild's root channels (general,
            # discussions): no other scope covers them
            if decl.id == "menu:admin":
                scope = f"{scope},root"
            item = TreeEnsureButton(
                scope, _label(catalog, button.label_key, locale) or "Sync now"
            )
        elif button.action:
            item = ActionButton(
                decl.id,
                button.action,
                _label(catalog, button.label_key, locale),
                emoji,
                disabled=button.disabled or not action_is_wired(decl.id, button.action),
            )
        else:
            item = discord.ui.Button(
                label=_label(catalog, button.label_key, locale),
                emoji=discord.PartialEmoji.from_str(emoji) if emoji else None,
                style=discord.ButtonStyle.secondary,
                disabled=True,
            )
        out.append(item.item if isinstance(item, ViewOpenButton) else item)
    return out


def _label(catalog: Any, key: str, locale: str, fallback: str = "?") -> str:
    if catalog is None or not key:
        return fallback
    rendered = catalog.render(key, locale)
    return rendered if rendered != key else fallback





async def _mod_folder_doors(
    bot: Any,
    guild_id: str,
    decl: Any,
    catalog: Any,
    locale: str,
) -> list[Any]:
    """Build the link buttons to a mod's own declared channels (its doors).

    The mod's home is its folder's front door: one link button per
    provisioned channel (the declared salons — general, annonces,
    admin...), one click each (#363).
    """
    import discord

    from botforge.discord.scope_pins import _tr
    from botforge.discord.ui.panels_provisioning import stored_channel_id

    name = str(decl.id).split(":")[-1]
    registry = getattr(bot, "registry", None)
    definition = registry.get(name) if registry is not None else None
    out: list[Any] = []
    for channel in (getattr(definition, "channels", None) or ()):
        key = str(getattr(channel, "key", "") or "")
        display = str(getattr(channel, "display_name", "") or "") or key
        if not key:
            continue
        channel_id = await stored_channel_id(guild_id, f"mod/{name}", key)
        if not channel_id or not str(channel_id).isdigit():
            continue
        label = _tr(catalog, f"ui.mods.homes.{name}", locale, name)
        del label
        out.append(
            discord.ui.Button(
                style=discord.ButtonStyle.link,
                url=f"https://discord.com/channels/{guild_id}/{channel_id}",
                label=display[:80],
            )
        )
    return out


async def _menu_action_row(
    bot: Any,
    guild_id: str,
    decl: Any,
    catalog: Any,
    locale: str,
) -> Any:
    """Assemble a menu's action row: declared + auto-injected, ordered.

    The SDK ORDER CONSTRAINT: the operator's tools (the admin flip on
    a home, the repair on an admin surface) are ALWAYS LAST — whatever
    the declaration or the injection order, the builder sorts.
    """
    row: Any = discord.ui.ActionRow[discord.ui.LayoutView]()
    # the GENERIC Profile button (#333): every game's home menu opens
    # with the clicker's profile — FIRST button, no game select, the
    # same target as the platform home. Injected by the SDK, never a
    # copy per game (a game that declares its own — aoe2 today — keeps
    # its declaration, no duplicate); a new game's home gets it for
    # free, the moment its menu exists.
    import re as _game_re

    from botforge.discord.scope_pins import _tr as _profile_tr

    _game_home = _game_re.match(r"^menu:games:(?P<game>[a-z0-9_-]+)$", str(decl.id))
    if _game_home and _game_home["game"] not in ("home", "admin") and not any(
        button.target == "panel:profile" for button in decl.buttons
    ):
        row.add_item(
            ViewOpenButton(
                "panel:profile",
                _profile_tr(catalog, "ui.homes.btn_profile", locale, "Profile"),
                "\U0001F464",
            )
        )
    for button in menu_buttons(decl, catalog, locale):
        row.add_item(button)
    # the GENERIC player-stats sync (owner 2026-12-01, rescoped
    # 2026-12-02): EVERY game's admin menu carries the button, the
    # guild scope of THAT game - the accounts of the guild's PRESENT
    # players on the menu's own game, a DIRECT run (in a game's scope,
    # never a game picker). The component is game-agnostic (a new
    # game plugs in without touching the routing)
    _game_admin = _game_re.match(r"^menu:game:(?P<game>[a-z0-9_-]+):admin$", str(decl.id))
    from botforge.discord.scope_pins import _tr as _sync_tr
    from botforge.discord.sync_stats import SyncScope, SyncStatsButton

    if _game_admin:
        row.add_item(
            SyncStatsButton(
                _sync_tr(catalog, "ui.sync_stats.button", locale, "Sync player stats"),
                SyncScope("guild", _game_admin["game"], guild_id),
            )
        )
    # the GLOBAL bot admin menu (owner 2026-12-02: "juste le menu bot
    # admin global et DM doit t'ouvrir la modal") gets its sync button
    # in build_declared_menu - its declared row already carries five
    # entries and Discord caps an action row at five children
    # the AUTO-INJECTED entries (#377): the mods/games home and admin
    # menus list the guild's INSTALLED items. The dev declares NOTHING;
    # the platform lists (the dev is constrained, not trusted).
    for button in await _auto_entries(bot, guild_id, decl.id, catalog, locale):
        row.add_item(button)
    # a MOD's home carries its folder's doors (its declared channels) —
    # the front door of its own salons (#363)
    if str(decl.id).startswith("menu:mod:") and not str(decl.id).endswith(":admin"):
        for button in await _mod_folder_doors(bot, guild_id, decl, catalog, locale):
            row.add_item(button)
    # the mod's BETA CONSOLE rides its admin surface (the SDK's generic
    # phase — the mod's registered twists, the phase toggle)
    if str(decl.id).startswith("menu:mod:") and str(decl.id).endswith(":admin"):
        from botforge.discord.mod_beta import beta_console_buttons
        from botforge.discord.scope_pins import _tr as _beta_tr

        for button in await beta_console_buttons(bot, guild_id, str(decl.id).split(":")[-2], _beta_tr):
            row.add_item(button)
    items = list(row.children)
    row = discord.ui.ActionRow[discord.ui.LayoutView]()
    for item in _operator_tools_last(items):
        row.add_item(item)
    return row


def _operator_tools_last(items: list[Any]) -> list[Any]:
    """Sort a menu row: the operator's tools (admin flips, repair) last.

    The SDK constraint: a home's Admin button and an admin surface's
    Réparer button are ALWAYS in the last position — the navigation
    entries come first, the operator's tools close the row. The
    declaration order and the injection order do not matter; the
    builder decides.
    """
    def is_operator_tool(item: Any) -> bool:
        """Tell an operator's tool (admin flip, repair) from a navigation entry."""
        # a DynamicItem WRAPS its component: the label and the emoji live
        # on ``item.item`` — reading the wrapper reads None and nothing
        # ever sorted (the 2026-11-13 merlin report: the repair stayed
        # first on every locale)
        inner = getattr(item, "item", item)
        emoji = getattr(getattr(inner, "emoji", None), "name", "") or ""
        label = str(getattr(inner, "label", "") or "")
        # the repair rides its 🔧 emoji AND its localized label
        return emoji in {"\U0001f513", "\U0001f527", "\U0001f528", "\U0001f504"} or label.lower().startswith(
            ("admin", "réparer", "repair")
        )

    return sorted(items, key=lambda item: 1 if is_operator_tool(item) else 0)


async def _auto_entries(
    bot: Any,
    guild_id: str,
    view_id: str,
    catalog: Any,
    locale: str,
) -> list[Any]:
    """Build the auto-injected entry buttons of a home/admin menu.

    menu:mods:home lists the INSTALLED mods; menu:mods:admin their
    admin surfaces; the games' home/admin mirror them — an item
    without its button is simply not installed: NOTHING grayed, no
    planned placeholders (owner direction 2026-11-13).
    """
    from botforge.discord.wiring import build_guild_access_service, guild_access_platform

    if view_id not in ("menu:mods:home", "menu:mods:admin", "menu:games:home", "menu:games:admin"):
        return []
    from botforge.discord.scope_pins import _tr

    registry = getattr(bot, "registry", None)
    access = build_guild_access_service()
    all_games, _all_mods = guild_access_platform()
    installed_games: set[str] = set()
    installed_mods: set[str] = set()
    if access is not None:
        try:
            installed_games = set(await access.enabled_games(guild_id))
            installed_mods = set(await access.enabled_mods(guild_id))
        except Exception:
            logger.warning("auto entries: the installed state unreadable — best-effort", exc_info=True)
    out: list[Any] = []
    from botforge.discord.mods_forum import load_game_declarations

    game_decls: dict[str, dict[str, Any]] = dict(
        load_game_declarations(getattr(getattr(bot, "config", None), "config_dir", None) or "config")
    )
    if view_id in ("menu:games:home", "menu:games:admin"):
        admin = view_id == "menu:games:admin"
        for game_key in all_games:
            if game_key not in installed_games:
                continue  # not installed on this guild: no button at all
            target = f"menu:game:{game_key}:admin" if admin else f"menu:games:{game_key}"
            label = _tr(catalog, f"ui.games.{game_key}.name", locale, game_key)
            # the emoji rides the declaration (#334: the visual identity is
            # data, never hardcoded); the LABEL drops its leading emoji —
            # the button carries it once, never twice (the merlin finding)
            emoji = str((game_decls or {}).get(game_key, {}).get("emoji", "") or "")
            plain_label = label.lstrip(emoji).strip() or label
            out.append(ViewOpenButton(target, plain_label, emoji))
        # the games home's doors (général, admin, catalogue) ride the
        # BODY's channel notice — the link buttons were redundant with
        # it (the 2026-11-13 merlin direction)
        return out
    admin = view_id == "menu:mods:admin"
    for mod_name in (registry.enabled() if registry is not None else ()):
        if mod_name not in installed_mods:
            continue  # not installed on this guild: no button at all
        target = f"menu:mod:{mod_name}:admin" if admin else f"menu:mod:{mod_name}"
        label = _tr(catalog, f"ui.mods.homes.{mod_name}", locale, mod_name)
        definition = registry.get(mod_name) if registry is not None else None
        emoji = str(getattr(definition, "emoji", "") or "") if definition is not None else ""
        plain_label = label.lstrip(emoji).strip() or label
        out.append(ViewOpenButton(target, plain_label, emoji))
    return out


async def _declared_menu_notice(
    bot: Any, guild_id: str, decl: Any, catalog: Any, locale: str, tree_scope: str
) -> str:
    """Pick the view's notice.

    A MOD view reads its own yaml, the LIST views scan the installed
    games/mods, the rest reads its tree scope — never a hardcoded
    folder (the 2026-11-13 merlin report).
    """
    import re

    from botforge.discord.scope_pins import _installed_scan_notice, _mod_notice, _tree_notice

    # The sub-channel lists live on each mod's and game's OWN pinned
    # home/admin surfaces (their channels), never on the ephemeral
    # menus: a mod view, a list view and a game/mod scope view all
    # render the roles line only (the owner direction, 2026-11-17).
    mod_view = re.match(r"^menu:mod:(?P<name>[a-z0-9_-]+)(?::admin)?$", decl.id)
    if mod_view is not None:
        return await _mod_notice(guild_id, mod_view["name"], catalog, locale, bot, with_channels=False)
    if decl.id in ("menu:mods:home", "menu:mods:admin"):
        return await _installed_scan_notice(guild_id, "mods", catalog, locale, bot, with_channels=False)
    if decl.id in ("menu:games:home", "menu:games:admin"):
        return await _installed_scan_notice(guild_id, "games", catalog, locale, bot, with_channels=False)
    if tree_scope:
        platform_scope = tree_scope == "bot"
        return await _tree_notice(
            guild_id, tree_scope, catalog, locale, bot=bot, with_channels=platform_scope
        )
    return ""


def _admin_sync_row(catalog: Any, locale: str) -> Any:
    """Build the bot admin menu's GLOBAL player-stats sync row.

    (owner 2026-12-02: "juste le menu bot admin global et DM doit
    t'ouvrir la modal") The bot admin menu and the DM panel are the
    modal's two homes: every player, every server, on the PICKED
    games. The game-scoped surfaces run their game directly, never a
    picker.
    """
    import discord

    from botforge.discord.scope_pins import _tr
    from botforge.discord.sync_stats import SyncScope, SyncStatsButton

    row = discord.ui.ActionRow[discord.ui.LayoutView]()
    row.add_item(
        SyncStatsButton(
            _tr(catalog, "ui.sync_stats.button", locale, "Sync player stats"),
            SyncScope("all"),
        )
    )
    return row


def build_declared_menu(bot: Any, view_id: str) -> Any:
    """Build a declared menu's layout: title, description, buttons, footer.

    The single menu builder: every declared menu renders through it,
    so the layout rules (i18n, admin/sync emojis, view id footer,
    channel notice) live in one place and every menu follows.
    """
    import discord


    decl = get_view(view_id)
    if decl is None:
        raise KeyError(f"undeclared view {view_id!r} — declare it in views_declared")

    async def _build(guild_id: str) -> discord.ui.LayoutView:

        from botforge.discord.scope_pins import (
        _catalog,
        _locale_of,
        _tr,
    )

        catalog = _catalog(bot)
        locale = await _locale_of(bot, guild_id)
        prefix = "ui.views." + view_id.replace(":", ".")
        # the bot's OWN display name titles the menus (owner 2026-12-01:
        # "n'affiche jamais BotForge aux utilisateurs") - the locale's
        # ``{bot}`` placeholder carries it, /home reads "🏰 <the bot>"
        from botforge.discord.bot_name import bot_display_name

        name = bot_display_name(bot)
        title = _tr(catalog, f"{prefix}.title", locale, view_id).replace("{bot}", name)
        description = _tr(catalog, f"{prefix}.description", locale).replace("{bot}", name)
        view = discord.ui.LayoutView(timeout=None)
        # the mod menus' STANDARD content (#378/#379): every mod's home
        # and admin render their declaration's presentation — a mod gets
        # its surfaces for free
        from botforge.discord.mod_standard import mod_standard_blocks

        standard_blocks = await mod_standard_blocks(bot, guild_id, view_id, _tr)
        header = f"# {title}"
        # the SDK constraint: an admin surface ALWAYS carries the open
        # padlock in its header (one glance tells the operator where they
        # stand) — declared per view never again, admin_surface decides
        title_emoji = "🔓" if getattr(decl, "admin_surface", False) else getattr(
            decl, "title_emoji", ""
        )
        if title_emoji:
            header = f"{header} {title_emoji}"
        blocks: list[Any] = [discord.ui.TextDisplay(header)]
        if description:
            blocks.append(discord.ui.TextDisplay(description))
        blocks.extend(standard_blocks)
        # only the menus that carry the language picker state the current
        # language: the operator sees what they are about to switch
        if any(button.action == "set-language" for button in decl.buttons):
            current = await _stored_locale(bot, guild_id)
            blocks.append(
                discord.ui.TextDisplay(
                    _tr_line(catalog, f"ui.views.{view_id.replace(':', '.')}.current_language", locale, current)
                )
            )
        # the pin scope is the channel ("games/general" or "games/aoe2/admin");
        # the tree scope is the folder ("games", "games/aoe2") — every menu
        # carries its scope's notice (the homes AND the admin surfaces)
        tree_scope = decl.scope.split("/general")[0].split("/admin")[0] if decl.scope else ""
        # the notice READS its scope's declaration: a MOD view lists the
        # mod's own channels (its yaml), the LIST views scan the
        # installed games/mods — never a hardcoded folder (the
        # 2026-11-13 merlin report)
        notice = await _declared_menu_notice(bot, guild_id, decl, catalog, locale, tree_scope)
        if notice:
            blocks.append(discord.ui.TextDisplay(notice))
        # an admin surface reads red: one glance tells the operator where they stand
        accent = discord.Colour(0xE74C3C) if getattr(decl, "admin_surface", False) else discord.Colour(0x5865F2)
        view.add_item(discord.ui.Container(*blocks, accent_colour=accent))
        row = await _menu_action_row(bot, guild_id, decl, catalog, locale)
        # a menu with NO buttons sends no row: Discord rejects an empty
        # action row (50035 "Must be between 1 and 5 in length") — the
        # placeholder mod menus (kingdom until its portage) stay renderable
        if len(row.children) > 0:
            view.add_item(row)
        # the GLOBAL player-stats sync: the bot admin menu is the
        # modal's guild-side home (its OWN row - the declared row
        # already carries five children, Discord's cap)
        # The bot admin menu (the pin AND the ephemeral home→admin both
        # render this builder) carries the GLOBAL player-stats sync
        # (the modal's guild-side home) and - on test guilds only, the
        # allowlist - the dev console; the buttons' own guards
        # re-check every click.
        if view_id == "menu:admin":
            view.add_item(_admin_sync_row(catalog, locale))
            from botforge.discord.console import AdminConsoleButton
            from botforge.discord.console_guilds import is_test_guild

            if is_test_guild(guild_id):
                console_row: discord.ui.ActionRow[discord.ui.LayoutView] = discord.ui.ActionRow()
                console_row.add_item(AdminConsoleButton())
                view.add_item(console_row)
        from botforge.discord.ui.view_footer import add_view_footer

        return add_view_footer(view, view_id)

    return _build
