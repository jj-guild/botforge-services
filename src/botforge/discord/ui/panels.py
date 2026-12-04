"""Panels SDK: the declarative contract for a guild's pinned menus.

A panel is a *frozen* surface: one pinned message per channel whose
page never changes. Its buttons open ephemeral views (navigation,
sub-menus, modals) — never in-place page swaps. The SDK owns the
whole lifecycle so a mod or a game never hand-rolls provisioning:

* ``PanelSpec`` declares the panel (name, channels, mode, heal,
  permissions, builder) — one dataclass, registered at boot;
* the provisioning applies the channel-tree rules
  (docs/architecture/channel-tree.md): per-scope folders, canonical
  order (général → discussions → data → décisions → admin, #483),
  read-only menu channels, guild-locale naming;
* autopin + autoheal: the pin is (re)created on the delete events
  and by the safety sweep; the registry key is
  ``view:<guild-id>:<slug>`` so the pin id survives reboots.

The single-Admin-button rule lives here too: public surfaces never
carry action buttons; they carry one ⚙️ Admin button whose callback
checks permissions and opens a state-greyed ephemeral management
menu (see ``admin_button``).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import discord


class PinMode(Enum):
    """How a panel's message is pinned in its channel."""

    LATEST_ONLY = "latest_only"
    ALL = "all"
    NONE = "none"


@dataclass(frozen=True)
class ChannelDecl:
    """One channel of a scope folder, tree-rule-declared.

    ``key`` is the stable resolution key (the heal matches on it,
    never on the translated name); ``label_key`` is the i18n key of
    the displayed name; ``kind`` picks text/forum/category;
    ``access`` picks public (everyone), readonly (read for all, no
    send for anyone), or admin (bot-admins only).
    """

    key: str
    label_key: str
    kind: str = "text"
    # the channel's declared GROUP (a category of its own inside the
    # scope — the mods' salons-as-data structure, #216 tranche I): the
    # group's display name rides here, resolved from the declaration
    group: str = ""
    # the GROUP declares itself admin-only: the group's category carries
    # the gate (bot allow + @everyone deny), resolved from the
    # declaration's channel_groups flag
    group_admin_only: bool = False
    # the GROUP's category sinks to the sidebar's very end (the
    # machine-room plumbing, category-bottom): parsed from the same
    # channel_groups flag family — asserted at provisioning AND by the
    # bottom heal pass
    group_bottom: bool = False
    # the channel's declared ACCESS POLICY (the salons-as-data gating,
    # #216 tranche I): everyone_view/view-roles/admin-only are data;
    # None = the simple access band applies
    policy: Any = None
    # the policy's view roles RESOLVED TO IDS (the persisted mapping is
    # the resolver — the display name is renamable, like the channels;
    # never a name lookup at apply time)
    view_role_ids: tuple[str, ...] = ()
    access: str = "public"
    position: int | None = None


@dataclass(frozen=True)
class PanelSpec:
    """One frozen pinned menu, tree-rule-declared."""

    name: str
    channel: str
    build: Callable[[str, str], Awaitable[discord.ui.LayoutView]]
    pin_mode: PinMode = PinMode.LATEST_ONLY
    autoheal: bool = True
    permissions: tuple[str, ...] = ()
    description_key: str = ""

    @property
    def registry_key(self) -> str:
        """The message-registry key: ``view:<guild-id>:<slug>``."""
        from botforge.core.ids import slug_id

        return f"view:{slug_id(self.name)}"


@dataclass(frozen=True)
class ScopeSpec:
    """One scope folder (a game or a mod) and its panels.

    The canonical order is applied by the provisioning from the
    declarations: général, discussions, data channels, décisions,
    admin (#483) — ``position`` (the declaration's own order) breaks
    ties inside a band.
    """

    scope: str
    category_key: str
    channels: tuple[ChannelDecl, ...] = field(default_factory=tuple)
    # the CATEGORY's own access band (owner 2026-12-03): the platform
    # scopes (bot, games, mods) are private bot-admins, the game/mod
    # scopes are public with their long label; ``public`` = no
    # restriction applied to the category itself.
    category_access: str = "public"
    panels: tuple[PanelSpec, ...] = field(default_factory=tuple)
    # the scope CATEGORY's own gate (the machine-room rule, Drasah
    # 18/11): when True the category denies @everyone view — only the
    # bot, the server staff and the resolved view roles see it. The
    # channels inside keep their own access bands (the gate is the
    # folder's front door, never the rooms'). Data-declared: views.yaml
    # (the platform scopes) or the mod's home_admin_only flag.
    category_admin_only: bool = False
    category_view_roles: tuple[str, ...] = ()
    # the view roles RESOLVED TO IDS (the persisted mapping is the
    # resolver — the display name is renamable)
    category_view_role_ids: tuple[str, ...] = ()
    # category-bottom (Drasah 20/11): a scope may declare its folder
    # pinned to the SIDEBAR'S VERY END — the plumbing folders (games
    # data, the mod machine rooms) sink below the players' surfaces.
    # Data-declared (views.yaml ``bottom`` / the mod's ``home_bottom``),
    # re-asserted by each provisioning pass AND the refresh cadence (a
    # category founded later lands below until the next assertion).
    category_bottom: bool = False


_REGISTRY: dict[str, ScopeSpec] = {}


def register_scope(spec: ScopeSpec) -> ScopeSpec:
    """Register one scope folder (idempotent; last wins)."""
    _REGISTRY[spec.scope] = spec
    return spec


def registered_scopes() -> tuple[ScopeSpec, ...]:
    """List every registered scope folder."""
    return tuple(_REGISTRY.values())


def admin_button(
    entity_id: str,
    kind: str,
    *,
    game_key: str = "",
    owned_by_guild: bool = False,
) -> discord.ui.Button[Any]:
    """Build the single ⚙️ Admin button of a public post.

    The tree rule: a public surface (a forum post) never carries
    action buttons — one Admin button opens the ephemeral management
    menu, permission-checked at click time, its buttons greyed by
    the entity's state. ``kind`` picks the management view
    (``map``, ``pool``, ``civ``).
    """
    import discord as _discord

    return _discord.ui.Button(
        label="Admin",
        emoji="\u2699",
        style=_discord.ButtonStyle.secondary,
        custom_id=f"panel:admin:{kind}:{entity_id}:{game_key}:{1 if owned_by_guild else 0}"[:100],
    )


__all__ = [
    "ChannelDecl",
    "PanelSpec",
    "PinMode",
    "ScopeSpec",
    "admin_button",
    "register_scope",
    "registered_scopes",
]
