r"""Console ops CLI: run the /console actions headless, from GitHub Actions.

The Discord surface (``botforge.discord.console``) and this CLI are the
**same actions through the same gates**: one capability, two entry
points. The Discord slash command runs interactively behind the
click-time guards; this CLI runs non-interactively (workflow_dispatch
from the PR keywords or the Actions UI) behind the workflow's own gates
(roster matrix on the keyword side, env allowlist here).

Fail-closed invariants (mirrored from the Discord surface, enforced
again at the CLI boundary \\u2014 the workflow is untrusted input):

- the deploy environment must not be prod
  (``BOTFORGE_DEPLOY_ENV``);
- the target guild must be on the env-defined test-guild allowlist
  (``BOTFORGE_TEST_GUILD_IDS``) \\u2014 ``all`` iterates that allowlist and
  nothing else, so a CLI run can never touch an undeclared guild;
- the allowlist is empty \\u2192 the destructive actions refuse to run
  anywhere (fail closed, same rule as the disabled buttons).

Usage (inside the env's botforge-core container, by env-console.yml):

    python -m botforge.cli.console_ops clean-managed --guild <id|all>
    python -m botforge.cli.console_ops nuke            --guild <id|all>
    python -m botforge.cli.console_ops reset-data      --guild <id|all>
    python -m botforge.cli.console_ops ensure-tree    --guild <id|all>
    python -m botforge.cli.console_ops adm-audit      --guild <id|all>
    python -m botforge.cli.console_ops discord-init  --guild <id|all> \
        --confirm REINIT [--mods mod1] [--games game1] [--lang fr] [--categories a,b]
    python -m botforge.cli.console_ops install --guild <id|all> \\
        --mods mod1,mod2 --games game1 [--no-propagate]
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import re
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import discord

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("botforge.cli.console_ops")

# The gateway must come up within this window or the run fails loudly
# (env-console.yml has no step timeout of its own).
_READY_TIMEOUT_S = 60

PROD_ENV_NAMES = ("prod", "production")


def _deploy_env() -> str:
    return os.environ.get("BOTFORGE_DEPLOY_ENV", "").strip().lower()


def _fail_closed_gates(guilds: list[str]) -> int:
    """Re-enforce the console gates at the CLI boundary; 0 = proceed."""
    env = _deploy_env()
    if env in PROD_ENV_NAMES:
        print(f"::error::console ops refuse to run on a production environment ({env!r})")
        return 1
    if not guilds:
        print("::error::no target guild: pass --guild <id|all> (never a default)")
        return 1
    from botforge.discord.console_guilds import allowed_test_guild_ids, is_test_guild

    allowlist = allowed_test_guild_ids()
    if not allowlist:
        print("::error::BOTFORGE_TEST_GUILD_IDS is empty — no guild may run console ops (fail closed)")
        return 1
    for guild_id in guilds:
        if not is_test_guild(guild_id):
            print(
                f"::error::guild {guild_id} is not on the env allowlist (BOTFORGE_TEST_GUILD_IDS) — refusing"
            )
            return 1
    return 0


def _resolve_targets(guild_arg: str) -> list[str]:
    """Resolve the --guild argument: one id, or the whole allowlist for all."""
    from botforge.discord.console_guilds import allowed_test_guild_ids

    if guild_arg == "all":
        return sorted(allowed_test_guild_ids())
    return [guild_arg]


def _parse_list(raw: str | None) -> list[str]:
    return [item.strip() for item in (raw or "").split(",") if item.strip()]


async def _reset_mod_data() -> dict[str, int]:
    """Wipe every ENABLED mod namespaced data + its Redis scope.

    reset-mod-data (Drasah 10/12, no survivors) : le reset-data
    historique ne vidait que les collections core — les données des
    mods vivent dans des collections namespacées ``<mod>:<name>``
    (ModStorage), vidées uniquement à l uninstall-with-data. Le nuke
    d une guilde de test doit les emporter : chaque mod ENABLED est
    vidé par SON namespace (rien hors ``<mod>:``, jamais) et son
    scope Redis ``mod:<mod>:`` est purgé.
    """
    import os

    from botforge.core.models.db import get_async_database
    from botforge.core.services.mod_registry import ModRegistry, load_mod_definitions
    from botforge.core.services.mod_storage import ModStorage
    from botforge.core.services.state import StateService
    from botforge.discord.console_ops_runner import _REPO_ROOT, CONFIG_DIR

    deleted: dict[str, int] = {}
    registry = ModRegistry(load_mod_definitions(CONFIG_DIR, _REPO_ROOT))
    mods = list(registry.enabled())
    database = get_async_database()
    for name in mods:
        try:
            deleted.update(await ModStorage(database, name).wipe_report())
        except Exception:
            print(f"::error::reset-data mod wipe failed ({name})")
            deleted[f"{name}:wipe"] = -1
    redis_uri = os.environ.get("REDIS_URI")
    if redis_uri and mods:
        state = StateService(redis_uri=redis_uri)
        try:
            await state.start()
            for name in mods:
                deleted[f"redis:mod:{name}"] = await state.purge_scope(f"mod:{name}")
        except Exception:
            print("::error::reset-data redis purge failed")
        finally:
            await state.close()
    return deleted


async def _wipe_all_data(guild: discord.Guild) -> dict[str, int]:
    """Wipe the guild's full data: the core collections, then every mod's own."""
    from botforge.discord.console import _reset_guild_data

    deleted: dict[str, int] = {}
    deleted.update(await _reset_guild_data(str(guild.id)))
    deleted.update(await _reset_mod_data())
    return deleted


async def _apply_action(
    guild: discord.Guild,
    action: str,
    mods: list[str],
    games: list[str],
    propagate: bool,
    lang: str | None = None,
    categories: list[str] | None = None,
    structure: bool = False,
) -> None:
    """Run one console action against one guild (the client is already ready)."""
    from botforge.discord.console import (
        _delete_managed_for_guild,
        _nuke_everything_for_guild,
    )
    from botforge.discord.console_ops_runner import (
        apply_ensure_tree_for_guild,
        apply_install_for_guild,
        apply_nuke_language_for_guild,
    )

    if action == "clean-managed":
        channels, roles = await _delete_managed_for_guild(guild)
        print(f"clean-managed done: {channels} channel(s), {roles} role(s) deleted")
    elif action == "nuke":
        channels, roles = await _nuke_everything_for_guild(guild)
        print(f"nuke done: {channels} channel(s), {roles} role(s) deleted")
        print(await apply_nuke_language_for_guild(guild, lang))
    elif action == "reset-data":
        deleted = await _wipe_all_data(guild)
        for name, count in sorted(deleted.items()):
            print(f"reset-data {name}: {count} document(s)")
    elif action == "install":
        print(await apply_install_for_guild(guild, mods, games, propagate, lang, categories))
    elif action == "ensure-tree":
        print(await apply_ensure_tree_for_guild(guild, lang, categories))
    elif action == "adm-audit":
        from botforge.discord.adm_audit import _audit_parts, adm_audit_json, build_adm_audit

        audit = await build_adm_audit(guild, getattr(guild, "client", None), with_content=not structure)
        parts = _audit_parts(audit)
        for index, part in enumerate(parts, start=1):
            print(f"--- adm-audit part {index}/{len(parts)} ---")
            print(adm_audit_json(part))
    elif action == "discord-init":
        await _apply_discord_init(guild, mods, games, propagate, lang, categories)


async def _apply_discord_init(
    guild: discord.Guild,
    mods: list[str],
    games: list[str],
    propagate: bool,
    lang: str | None = None,
    categories: list[str] | None = None,
) -> None:
    """Run the whole reinitialization as ONE narrative (#421, phase 1).

    nuke → reset-data → install → ensure-tree, each step logged in the
    same run, the pins and the players forum landing live (no restart —
    owner 2026-12-03: nobody restarts a 50-guild bot). A failure stops
    the chain AT its step; every step is idempotent, so re-running the
    same command resumes (the completed steps converge to zero change).
    """
    from typing import Any

    from botforge.core.services.reinit_guard import (
        clear_reinit_guard,
        set_reinit_guard,
    )
    from botforge.discord.console import _nuke_everything_for_guild
    from botforge.discord.console_ops_runner import (
        apply_ensure_tree_for_guild,
        apply_install_for_guild,
        apply_nuke_language_for_guild,
    )

    # the LIVE bot keeps serving this guild while the chain runs — its
    # healing cadences would re-create the nuked surfaces and RACE the
    # install (duplicated channels and pins): the guard freezes them for
    # the whole chain, cleared here (the TTL is the crashed-run backstop)
    await set_reinit_guard(str(guild.id))
    steps: tuple[tuple[str, Any], ...] = (
        ("nuke", lambda: _nuke_everything_for_guild(guild)),
        ("reset-data", lambda: _wipe_all_data(guild)),
        ("install", lambda: apply_install_for_guild(guild, mods, games, propagate, lang, categories)),
        ("ensure-tree", lambda: apply_ensure_tree_for_guild(guild, lang, categories)),
    )
    total = len(steps)
    try:
        for index, (name, run_step) in enumerate(steps, start=1):
            print(f"--- discord-init step {index}/{total}: {name}")
            try:
                result = await run_step()
            except Exception:
                print(
                    f"::error::discord-init FAILED at step {index}/{total} ({name}) — re-run the same "
                    "command to resume (every step is idempotent)"
                )
                raise
            if name == "nuke":
                channels, roles = result
                print(f"nuke done: {channels} channel(s), {roles} role(s) deleted")
                print(await apply_nuke_language_for_guild(guild, lang))
            elif name == "reset-data":
                for collection, count in sorted(result.items()):
                    print(f"reset-data {collection}: {count} document(s)")
            else:
                print(result)
        print("discord-init complete — the tree, the pins and the players forum are live.")
    finally:
        await clear_reinit_guard(str(guild.id))


async def _run(
    action: str,
    guilds: list[str],
    mods: list[str],
    games: list[str],
    propagate: bool,
    lang: str | None = None,
    categories: list[str] | None = None,
    structure: bool = False,
) -> int:
    """Run one action against each target guild through a real Discord client."""
    import discord

    token = os.environ.get("DISCORD_TOKEN", "")
    if not token:
        print("::error::DISCORD_TOKEN is required (the CLI drives a real Discord client)")
        return 1

    intents = discord.Intents.default()
    intents.guilds = True
    intents.members = True
    client = discord.Client(intents=intents)

    ready: asyncio.Event = asyncio.Event()

    @client.event
    async def on_ready() -> None:
        """Signal the gateway's readiness to the runner's waiter."""
        ready.set()

    async with client:
        # login() only authenticates over HTTP; the gateway must run for
        # wait_until_ready() to ever fire — start it as a task and wait for
        # the ready event with a hard timeout (a hung gateway must fail the
        # workflow instead of wedging the job forever).
        gateway = asyncio.create_task(client.start(token))
        try:
            await asyncio.wait_for(ready.wait(), timeout=_READY_TIMEOUT_S)
        except TimeoutError:
            print(f"::error::the Discord gateway never became ready within {_READY_TIMEOUT_S}s")
            await client.close()
            await asyncio.gather(gateway, return_exceptions=True)
            return 1
        exit_code = 0
        for guild_id in guilds:
            guild = client.get_guild(int(guild_id))
            if guild is None:
                print(f"::error::guild {guild_id} not visible to this bot token")
                exit_code = 1
                continue
            print(f"=== console {action} on guild {guild_id} ({guild.name}) ===")
            try:
                from botforge.core.services.provision_lease import (
                    acquire_provision_lease,
                    release_provision_lease,
                )

                lease = await acquire_provision_lease(
                    guild_id, f"console:{action}", wait=True, timeout=1800.0
                )
                try:
                    await _apply_action(
                        guild, action, mods, games, propagate, lang, categories, structure
                    )
                finally:
                    await release_provision_lease(guild_id, lease)
            except Exception:
                logger.exception("console %s failed on guild %s", action, guild_id)
                exit_code = 1
        await client.close()
        await asyncio.gather(gateway, return_exceptions=True)
        return exit_code


def main(argv: list[str] | None = None) -> int:
    """CLI main; return the process exit code."""
    parser = argparse.ArgumentParser(
        prog="botforge console-ops",
        description="Run the /console actions headless against the env's test guilds (fail-closed).",
    )
    sub = parser.add_subparsers(dest="action", required=True)
    for name, help_text in [
        ("clean-managed", "delete only what the bot created (channels, mod roles, bot-admins role)"),
        ("nuke", "delete every channel, category and role of the target guild(s)"),
        ("reset-data", "wipe the target guild(s) persisted data — isolated, nothing global"),
        ("install", "set the mods/games grants, clean uninstalled, provision installed"),
        ("ensure-tree", "re-provision the guild's declared platform tree (the reset-data inverse)"),
        ("adm-audit", "read-only dump of the guild's live architecture (JSON)"),
        (
            "discord-init",
            "ONE run: nuke + reset-data + install + ensure-tree (needs --confirm REINIT; idempotent, resumable)",
        ),
    ]:
        action_parser = sub.add_parser(name, help=help_text)
        action_parser.add_argument(
            "--guild", required=True, help="target guild id, or 'all' for every allowlisted guild"
        )
        # Registered on EVERY action: env-console passes the flags
        # unconditionally (they are empty for the actions that ignore
        # them), so the argparse shape must accept them everywhere.
        action_parser.add_argument("--mods", default="", help="comma-separated mod ids (install only)")
        action_parser.add_argument("--games", default="", help="comma-separated game keys (install only)")
        action_parser.add_argument(
            "--no-propagate",
            action="store_true",
            help="skip the mod→game / game→mod propagation rules (install only)",
        )
        action_parser.add_argument(
            "--lang",
            default="",
            help="force the provisioning language (e.g. fr); default: the server's own",
        )
        action_parser.add_argument(
            "--categories",
            default="",
            help="desired platform scopes (comma-separated, e.g. games/aoe2,bot) — install converges to them",
        )
        action_parser.add_argument(
            "--confirm",
            default="",
            help="the destructive gate: REINIT for discord-init, NUKE for nuke",
        )
        action_parser.add_argument(
            "--structure",
            action="store_true",
            help="adm-audit only: structure and gates only, no message content",
        )
    args = parser.parse_args(argv if argv is not None else sys.argv[1:])

    guilds = _resolve_targets(args.guild)
    if _fail_closed_gates(guilds):
        return 1
    mods = _parse_list(getattr(args, "mods", ""))
    games = _parse_list(getattr(args, "games", ""))
    if args.action in ("install", "discord-init") and len(mods) > 1:
        print(
            f"::error::a server runs 0 or 1 mod, never several (got {len(mods)}: "
            f"{','.join(mods)}) — pass one mod id or none"
        )
        return 1
    if args.action == "discord-init":
        confirm = (getattr(args, "confirm", "") or "").strip()
        if confirm != "REINIT":
            print("::error::discord-init is destructive (nuke + reset-data) — it needs --confirm REINIT")
            return 1
        from botforge.discord.console_ops_runner import known_console_names

        known_games, known_mods = known_console_names()
        unknown = [g for g in games if g not in known_games] + [m for m in mods if m not in known_mods]
        if unknown:
            print(
                f"::error::unknown game/mod {unknown} — the closed allowlist is "
                f"games={list(known_games)}, mods={list(known_mods)}; refused BEFORE any destructive step"
            )
            return 1
    lang = (getattr(args, "lang", "") or "").strip().lower()
    if lang and not re.fullmatch(r"[a-z]{2,5}", lang):
        print(f"::error::--lang wants a language code (e.g. fr), not {lang!r}")
        return 1
    categories = _parse_list(getattr(args, "categories", "")) or None
    structure = bool(getattr(args, "structure", False))
    return asyncio.run(
        _run(
            args.action,
            guilds,
            mods,
            games,
            not getattr(args, "no_propagate", False),
            lang=lang or None,
            categories=categories,
            structure=structure,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
