"""The platform's channel-tree scopes — generated from views.yaml.

The scopes section of ``config/views.yaml`` is the single source of
truth (botforge#179): the loader turns it into the ScopeSpec the
Panels SDK provisions (channels, categories, access bands). The
sync button re-provisions from the same declaration; a missing or
broken section fails loudly at boot.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from botforge.discord.ui.panels import ChannelDecl, ScopeSpec

CONFIG = Path("config/views.yaml")


def load_scopes_config(config_dir: Path | str | None = None) -> dict[str, Any]:
    """Read the scopes section of the views config."""
    path = Path(config_dir) / "views.yaml" if config_dir else CONFIG
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    scopes = (data or {}).get("scopes")
    if not isinstance(scopes, dict):
        raise ValueError(f"{path}: the views config must carry a 'scopes' mapping")
    return scopes


def _access_kwargs(raw: dict[str, Any]) -> dict[str, Any]:
    """Parse one scope's access contract (the one vocabulary).

    The canonical shape is ``position`` + ``access: {read, write,
    deny}``; the legacy spellings (``category_access: admin``,
    ``admin_only``, ``bottom``) map onto it — one rule, either
    spelling.
    """
    access = raw.get("access") or {}
    if not isinstance(access, dict):
        raise ValueError("views config: a scope's access must be a mapping")
    read = tuple(str(s) for s in access.get("read", ()) or ())
    write = tuple(str(s) for s in access.get("write", ()) or ())
    deny = tuple(str(s) for s in access.get("deny", ()) or ())
    gated = str(raw.get("category_access", "public") or "public") == "admin" or bool(
        raw.get("admin_only", False)
    )
    if gated and not read:
        # the legacy gate: the platform's admin band, read and write
        read = ("bot-admins",)
        write = write or ("bot-admins",)
    position = raw.get("position")
    if position is None:
        position = 90 if raw.get("bottom") else 50
    gated = "all" not in (read or ("all",))
    # a scope with NO category (the root folder) never gates — there is
    # no front door to hide
    if not str(raw.get("category", "") or ""):
        gated = False
    return {
        "category_read": read or ("all",),
        "category_write": write,
        "category_deny": deny,
        "category_admin_only": gated,
        "position": int(position),
        "category_bottom": int(position) >= 90,
    }


def scopes_from_config(config_dir: Path | str | None = None) -> dict[str, ScopeSpec]:
    """Turn the YAML scopes into ScopeSpecs (fail loudly on a bad entry)."""
    scopes = load_scopes_config(config_dir)
    out: dict[str, ScopeSpec] = {}
    for scope, raw in scopes.items():
        if not isinstance(raw, dict):
            raise ValueError(f"views config: scope {scope!r} must be a mapping")
        channels = []
        for index, decl in enumerate(raw.get("channels", []) or []):
            # the declaration IS the order (#483): an explicit ``position:``
            # wins, the declaration index is the floor — the provisioning
            # lands the declared order, never creation-order luck
            channels.append(
                ChannelDecl(
                    key=str(decl["key"]),
                    label_key=str(decl.get("label", "")),
                    kind=str(decl.get("kind", "text")),
                    access=str(decl.get("access", "public")),
                    position=int(decl.get("position", index)),
                )
            )
        out[str(scope)] = ScopeSpec(
            scope=str(scope),
            category_key=str(raw.get("category", "") or ""),
            channels=tuple(channels),
            # the ACCESS CONTRACT (the one vocabulary — see the panels
            # module docstring): read/write/deny subjects + the numeric
            # position. The legacy spellings (category_access: admin,
            # admin_only, bottom) still map onto it.
            **_access_kwargs(raw),
        )
    return out


def register_platform_scopes(config_dir: Path | str | None = None) -> None:
    """Register every declared scope (idempotent, boot-time)."""
    from botforge.discord.ui.panels import register_scope

    for spec in scopes_from_config(config_dir).values():
        register_scope(spec)


__all__ = ["load_scopes_config", "register_platform_scopes", "scopes_from_config"]
