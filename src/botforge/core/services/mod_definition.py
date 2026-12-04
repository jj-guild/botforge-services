"""Mod declaration contracts: what a mod needs from the platform.

A mod declares its channel categories, roles, workflows and commands in its
YAML config (``config/mods/<mod>.yaml``); the core provisions them
automatically. Mods never extend core enums and never hardcode platform IDs.

Reference: botforge-services#26, ADR-0003 (channel categories).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class ChannelAccessPolicy:
    """A channel's declared audience (botforge-services#57).

    The declaration is the source of truth; the platform overwrites are
    the runtime state, compared by the ChannelAuditService (drift).
    The ``view``/``post``/``deny_view`` lists carry STABLE role KEYS
    (``kingdom_admin`` — the one access vocabulary, see the panels
    module docstring): a display name is renamable and is NEVER a
    config key; the keys resolve to ids through the persisted role
    mapping at provisioning time.
    """

    view: tuple[str, ...] = ()
    post: tuple[str, ...] = ()
    deny_view: tuple[str, ...] = ()
    """Roles that must LOSE sight of the channel (conscription-4-salons).

    The inverse audience: a declaration may say « everyone sees this
    channel EXCEPT the holders of role X » — a channel that DISAPPEARS
    once its step is passed (the register salon of a parcours). The
    declaration stays the source of truth; the audit expects the deny
    overwrite to exist, exactly like a view one.
    """
    everyone_view: bool = True
    everyone_post: bool = False
    bot_overwrite: bool = True

    def to_dict(self) -> dict[str, object]:
        """Serialize for persistence and the platform seam."""
        return {
            "view": [str(v) for v in self.view],
            "post": [str(v) for v in self.post],
            "deny_view": [str(v) for v in self.deny_view],
            "everyone_view": self.everyone_view,
            "everyone_post": self.everyone_post,
            "bot_overwrite": self.bot_overwrite,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChannelAccessPolicy:
        """Rebuild a policy from its persisted form."""
        return cls(
            view=tuple(str(v) for v in (data.get("view") or ())),
            post=tuple(str(v) for v in (data.get("post") or ())),
            deny_view=tuple(str(v) for v in (data.get("deny_view") or ())),
            everyone_view=bool(data.get("everyone_view", True)),
            everyone_post=bool(data.get("everyone_post", False)),
            bot_overwrite=bool(data.get("bot_overwrite", True)),
        )


@dataclass(frozen=True, slots=True)
class ChannelCategoryDef:
    """A channel category declared by a mod.

    Addressed at runtime as ``mod:key`` (e.g. ``ladder:ladder_rankings``).
    """

    key: str
    display_name: str
    description: str = ""
    per_instance: bool = False
    access: ChannelAccessPolicy = ChannelAccessPolicy()
    # the channel's declared GROUP — the group's display name resolved
    # from the declaration's channel_groups (the salons-as-data
    # structure, #216 tranche I); empty = the mod's root folder
    group: str = ""
    # the GROUP's declared ACCESS CONTRACT (the one vocabulary — see
    # the panels module docstring): read/write/deny subjects by STABLE
    # role key, never display names; the derived flags ride the
    # provisioning machinery
    group_read: tuple[str, ...] = ("all",)
    group_write: tuple[str, ...] = ()
    group_deny: tuple[str, ...] = ()
    group_position: int | None = None
    # the DERIVED machinery flags (computed by the registry parser from
    # the group's access contract — the group gates its category when
    # the read band is not ``all``, sinks at position >= 90)
    group_admin_only: bool = False
    group_bottom: bool = False
    # the channel is admin-only (the declaration's flag): @everyone is
    # gated, the mod's admin role carries the grant
    admin_only: bool = False
    # the channel's declared POSITION inside its band (the sidebar's
    # order is data, #216): ties break on it, then on the key
    position: int | None = None
    # MANUAL salon (vitrine-v1, Drasah 26/11): the channel is DECLARED
    # (its name, its access policy stay data) but the provisioning
    # NEVER creates it — the organiser creates it on demand (the mod's
    # atelier) and positions it by hand; the resolution stays by
    # STORED ID, so everything wired to it follows the hand-made move
    manual: bool = False


@dataclass(frozen=True, slots=True)
class RoleDef:
    """A role declared by a mod, referenced by logical role key."""

    key: str
    display_name: str
    color: int = 0x99AAB5
    hoisted: bool = False
    description: str = ""
    per_season: bool = False


@dataclass(frozen=True, slots=True)
class ScopeOverrideDef:
    """One platform-scope override declared by a mod (owner 2026-12-04).

    The ACTIVE mod may re-shape the CORE views.yaml scopes: their
    sidebar position and their access subjects (the same one vocabulary
    — STABLE role keys, never display names). The override applies to
    the REGISTERED platform scope; an unknown scope is a loud drift.
    """

    scope: str
    position: int | None = None
    read: tuple[str, ...] = ()
    write: tuple[str, ...] = ()
    deny: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ModDefinition:
    """A mod's complete declaration: the core provisions from this only."""

    name: str
    enabled: bool = True
    seasonal: bool | None = None
    channel_categories: tuple[ChannelCategoryDef, ...] = field(default_factory=tuple)
    roles: tuple[RoleDef, ...] = field(default_factory=tuple)
    workflows: tuple[str, ...] = field(default_factory=tuple)
    commands: tuple[str, ...] = field(default_factory=tuple)
    dependencies: tuple[str, ...] = field(default_factory=tuple)
    required_games: tuple[str, ...] = field(default_factory=tuple)
    private: bool = False
    owner_ids: tuple[str, ...] = field(default_factory=tuple)
    default_active: bool = False
    emoji: str = ""
    # the ACTIVE mod overrides the platform scopes' placement: the
    # positions and the access subjects of the CORE views.yaml scopes
    scope_overrides: tuple[ScopeOverrideDef, ...] = field(default_factory=tuple)
    # the mod's HOME folder is CORE LAW, never mod-declared (owner
    # 2026-12-04): every mod's home (« mod/<name> ») is the machine
    # room — position 90 (the sidebar's tail), read [bot-admins,
    # <mod>_*] (the platform's admin band + the mod's namespaced role
    # KEYS, resolved through the persisted mapping), write
    # [bot-admins]. The declaration carries NO gate keys for it (see
    # the panels module docstring: the one access vocabulary).

    def is_private(self) -> bool:
        """Whether the mod is reserved (bot admins + declared owners)."""
        return self.private

    def owned_by(self, user_id: str) -> bool:
        """Whether one Discord user id is a declared owner of this mod."""
        return str(user_id) in self.owner_ids

    def require_seasonal(self) -> bool:
        """Return the declared mod type; fail loudly when undeclared.

        The mod type (seasonal or permanent) is **mandatory** at
        declaration time: the admin-surface machinery branches on it
        (a lifecycle panel + per-season salon for a seasonal mod, a
        guild-level config panel for a permanent one).
        """
        if self.seasonal is None:
            raise ValueError(
                f"Mod '{self.name}' must declare 'seasonal: true|false' in config/mods/" + self.name + ".yaml"
            )
        return self.seasonal

    def channel_category(self, key: str) -> ChannelCategoryDef:
        """Return the declared channel category for a key, fail loudly."""
        for cat in self.channel_categories:
            if cat.key == key:
                return cat
        raise KeyError(
            f"Mod '{self.name}' does not declare channel category '{key}'. Add it to config/mods/" + self.name + ".yaml"
        )

    def role(self, key: str) -> RoleDef:
        """Return the declared role for a key, fail loudly."""
        for role in self.roles:
            if role.key == key:
                return role
        raise KeyError(f"Mod '{self.name}' does not declare role '{key}'. Add it to config/mods/" + self.name + ".yaml")
