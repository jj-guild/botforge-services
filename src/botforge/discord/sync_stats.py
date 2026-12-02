"""The GENERIC player-stats sync: one component, three scopes (owner 2026-12-01).

Every game's admin surface needs the SAME tool: force the players'
stats refresh (and fetch their missing matches when ``last_match``
moved). The component is therefore GAME-AGNOSTIC and SCOPE-DRIVEN:

- ``player`` - the displayed player's accounts on the panel's game
  (the players forum's admin bar): guarded by the player himself or
  a BOT_ADMINS operator
- ``guild`` - the accounts of the players PRESENT in the clicked
  guild, on that game (every game's admin menu carries the button):
  guarded by a BOT_ADMINS operator
- ``all`` - every player's accounts, every server, on the PICKED
  games (the bot admin menu and the DM admin panel): guarded by a
  BOT_ADMINS operator

The GAME-SCOPED surfaces (player, guild) run their game's sync
DIRECTLY - never a game picker (owner 2026-12-02: "quand on est
 dans le scope d'un jeu, ne propose pas de choisir le jeu"); only
the GLOBAL surfaces (the bot admin menu, the DM panel) open the
modal whose games select carries every game by design. One button,
one wire: ``sync:stats:<kind>[:<game>[:<target>]]``. The GATED rule
rides the shared seam: statuses refresh for all, the HEAVY history
fetch only where the account's ``last_match`` moved.

The discord layer never touches a provider (rule 4): the game
service owns the call, one seam per game key.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from typing import Any

import discord

from botforge.discord.commands_i18n import reply, tr

logger = logging.getLogger("botforge.sync_stats")

_NS = "sync:stats"

BUTTON_LABEL_KEY = "ui.sync_stats.button"

# the PLAYER scope's own label (owner 2026-12-02): the player panel's
# bar speaks of the DISPLAYED player's stats - never "des joueurs"
BUTTON_PLAYER_LABEL_KEY = "ui.sync_stats.button_player"


def scope_label_key(kind: str) -> str:
    """Return the button label key of one scope (the player has its own)."""
    return BUTTON_PLAYER_LABEL_KEY if kind == "player" else BUTTON_LABEL_KEY


@dataclass(frozen=True)
class SyncScope:
    """The sync's player scope: the kind, its game, its target id.

    ``player`` carries the displayed player's user id and the panel's
    game; ``guild`` the clicked guild's id and the menu's game - both
    are GAME-SCOPED (owner 2026-12-02: "quand on est dans le scope
    d'un jeu, ne propose pas de choisir le jeu" - the click runs the
    game's sync directly, never a game picker); ``all`` carries
    nothing (every server, every game - the GLOBAL surfaces, the bot
    admin menu and the DM panel, open the games modal).
    """

    kind: str
    game: str = ""
    target: str = ""

    @property
    def custom_id(self) -> str:
        """Render the wire id: ``sync:stats:<kind>[:<game>[:<target>]]``."""
        cid = f"{_NS}:{self.kind}"
        if self.game:
            cid = f"{cid}:{self.game}"
        return f"{cid}:{self.target}"[:100] if self.target else cid

    @classmethod
    def from_match(cls, kind: str, game: str = "", target: str = "") -> SyncScope:
        """Rebuild a scope from the wire (an unknown kind degrades to all).

        The all scope carries NO game, NO target - a stale value on
        the wire never leaks into the id.
        """
        safe_kind = kind if kind in ("player", "guild", "all") else "all"
        safe_game = game if safe_kind in ("player", "guild") and re.fullmatch(r"[a-z0-9_-]+", game) else ""
        safe_target = target if str(target).isdigit() and safe_kind in ("player", "guild") else ""
        return cls(safe_kind, safe_game, safe_target)


async def sync_game_stats(game_key: str, profile_ids: list[str]) -> dict[str, Any]:
    """Run the GATED stats sync through the game service (rule 4).

    The scopes' shared seam (owner 2026-12-01): statuses refresh for
    every account, the HEAVY history fetch rides only where the
    account's ``last_match`` moved - "si last match date modifiée,
    récupérer les matchs manquants". The discord layer never touches
    a provider: the game service owns the call. Returns the reply's
    counts (ok, synced, histories, error).
    """
    ids = sorted({str(p) for p in profile_ids if str(p)})
    if not ids:
        return {"ok": True, "synced": 0, "histories": 0, "error": ""}
    uri = os.environ.get(f"GAME_{str(game_key).upper()}_URI", "")
    if not uri:
        return {"ok": False, "synced": 0, "histories": 0, "error": "game service not wired"}
    if game_key != "aoe2":
        return {"ok": False, "synced": 0, "histories": 0, "error": f"no stats client for {game_key}"}
    from botforge.game_aoe2.client import GameDataClient

    try:
        return dict(await GameDataClient(uri).sync_stats(ids, wait=True))
    except Exception as exc:
        return {"ok": False, "synced": 0, "histories": 0, "error": f"{type(exc).__name__}: {exc}"[:200]}


async def game_sync_options() -> list[discord.SelectOption]:
    """Build the games picker's options: the known games, aoe2 first.

    The select carries EVERY game by design (owner 2026-12-01): the
    picker answers "which games", the SCOPE answers "which players" -
    a new game never touches the modal.
    """
    options = [discord.SelectOption(label="Age of Empires II", value="aoe2", default=True)]
    try:
        from botforge.discord.home import _game_select_options

        options = list(await _game_select_options())[:25] or options
    except Exception:
        logger.debug("the game options read failed - the default stands", exc_info=True)
    return options[:25]


async def _guild_member_ids(client: Any, guild_id: str) -> set[int]:
    """Resolve the guild's member ids (empty when the roster is unreadable).

    The guild scope syncs ONLY the players PRESENT in the guild
    (owner 2026-12-01) - an unreadable roster syncs NOBODY, never
    everyone (fail-closed: the sync is heavy, a wrong "all" floods
    the upstream).
    """
    guild = None
    getter = getattr(client, "get_guild", None)
    if getter is not None and str(guild_id).isdigit():
        guild = getter(int(guild_id))
    if guild is None:
        return set()
    try:
        from botforge.discord.member_cache import guild_members

        members = await guild_members(guild)
    except Exception:
        logger.warning("SYNC STATS: the guild roster read failed (%s)", guild_id, exc_info=True)
        return set()
    return set(members or {})


async def _scoped_profiles(
    registration: Any, scope: SyncScope, game_key: str, client: Any
) -> list[str]:
    """Resolve ONE game's profile ids inside the scope.

    ``player`` reads the user's bindings; ``guild`` filters the game's
    bindings down to the guild's PRESENT members; ``all`` reads the
    game's every binding. The heavy read stays one query per game.
    """
    if scope.kind == "player":
        bindings = await registration.list_bindings(scope.target)
        return [
            str(b.get("profile_id", ""))
            for b in bindings
            if str(b.get("game_key", "")) == game_key and str(b.get("profile_id", ""))
        ]
    bindings = await registration.list_bindings_for_game(game_key)
    if scope.kind == "guild":
        members = await _guild_member_ids(client, scope.target)
        if not members:
            return []
        bindings = [
            b
            for b in bindings
            if str(b.get("user_id", "")).isdigit() and int(str(b.get("user_id", ""))) in members
        ]
    return [str(b.get("profile_id", "")) for b in bindings if str(b.get("profile_id", ""))]


def _bot_admin_ids(interaction: discord.Interaction) -> set[str]:
    """Read the BOT_ADMINS user ids (the guild/all scope's gate).

    ``status_service.bot_admins`` is the TUPLE of operator ids - the
    merlin 2026-12-02 refusal: a ``.user_ids`` read on it always
    returned empty and EVERY operator was denied the sync modal.
    """
    admins = getattr(getattr(interaction.client, "status_service", None), "bot_admins", ())
    return {str(uid) for uid in tuple(admins or ())}


class SyncStatsModal(discord.ui.Modal):
    """The player-stats sync picker: the games, multi-selected.

    Every scope opens the SAME modal (owner 2026-12-01): the select
    carries every game, the SCOPE decides whose accounts sync. Every
    select in a modal rides a label (the SDK constraint) and a choice
    is the point: required, min one game, capped at Discord's 25.
    """

    def __init__(
        self,
        title: str,
        games_label: str,
        options: list[discord.SelectOption],
        scope: SyncScope,
    ) -> None:
        super().__init__(title=title[:45], timeout=None)
        self.scope = scope
        self.games: discord.ui.Select[Any] = discord.ui.Select(
            placeholder=games_label[:100],
            options=options[:25],
            min_values=1,
            max_values=min(len(options[:25]), 25),
            custom_id=f"{_NS}:games",
        )
        # a bare select inside a modal is silently rejected by the API -
        # the Label wrapper is REQUIRED (the modal constraint)
        self.add_item(discord.ui.Label(text=games_label[:45], component=self.games))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Defer (the sync is heavy), sync every picked game, report."""
        await interaction.response.defer(ephemeral=True, thinking=True)
        registration = getattr(interaction.client, "registration_service", None)
        picked = [str(v) for v in (self.games.values or [])]
        if not picked or registration is None:
            await interaction.followup.send(await reply(interaction, "sync_stats.no_game"), ephemeral=True)
            return
        lines: list[str] = []
        total_accounts = 0
        total_histories = 0
        for game_key in picked:
            try:
                profiles = await _scoped_profiles(registration, self.scope, game_key, interaction.client)
            except Exception:
                logger.warning("SYNC STATS: the bindings read failed (%s)", game_key, exc_info=True)
                profiles = []
            if not profiles:
                lines.append(await reply(interaction, "sync_stats.skipped", game=game_key))
                continue
            result = await sync_game_stats(game_key, profiles)
            if result.get("ok"):
                accounts = int(result.get("synced", 0))
                histories = int(result.get("histories", 0))
                total_accounts += accounts
                total_histories += histories
                lines.append(
                    await reply(
                        interaction,
                        "sync_stats.done",
                        game=game_key,
                        accounts=accounts,
                        histories=histories,
                    )
                )
            else:
                # a REAL failure names its error - never the generic
                # "service absent" (the wire's own word decides)
                lines.append(
                    await reply(
                        interaction,
                        "sync_stats.error",
                        game=game_key,
                        error=str(result.get("error", ""))[:150],
                    )
                )
        summary = await reply(
            interaction, "sync_stats.summary", accounts=total_accounts, histories=total_histories
        )
        await interaction.followup.send(summary + "\n" + "\n".join(lines), ephemeral=True)


class SyncStatsButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=rf"{_NS}:(?P<kind>player|guild|all)(?::(?P<game>[a-z0-9_-]+)(?::(?P<target>\d+))?)?",
):
    """The player-stats sync, game-scoped or global (owner 2026-12-02).

    ONE component, three scopes: the GAME-SCOPED surfaces run their
    game's sync DIRECTLY - never a game picker ("quand on est dans le
    scope d'un jeu, ne propose pas de choisir le jeu"): every game's
    admin menu (the guild's players, that game), the players forum's
    admin bar (the displayed player, the panel's game). The GLOBAL
    surfaces - the bot admin menu and the DM admin panel - open the
    games modal (the picker answers "which games", the scope answers
    "which players"). The GATED rule rides the shared seam either way.
    """

    def __init__(self, label: str, scope: SyncScope) -> None:
        self.scope = scope
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                emoji="\U0001F504",
                style=discord.ButtonStyle.secondary,
                custom_id=scope.custom_id,
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item[Any],
        match: re.Match[str],
        /,
    ) -> SyncStatsButton:
        """Rebuild from the wire (the scope rides the custom id)."""
        del item
        kind = match.group("kind") or ""
        label = await tr(
            interaction, scope_label_key(kind), "Sync player stats" if kind == "player" else "Sync stats"
        )
        return cls(
            label,
            SyncScope.from_match(kind, match.group("game") or "", match.group("target") or ""),
        )

    async def _run_guarded(self, interaction: discord.Interaction) -> None:
        """Run ONE game's sync for the scope - the direct, pickerless path."""
        # the sync is HEAVY: the ACK lands inside the window, the
        # verdict rides the followup
        await interaction.response.defer(ephemeral=True, thinking=True)
        registration = getattr(interaction.client, "registration_service", None)
        game = self.scope.game
        if not game or registration is None:
            await interaction.followup.send(await reply(interaction, "sync_stats.no_game"), ephemeral=True)
            return
        try:
            profiles = await _scoped_profiles(registration, self.scope, game, interaction.client)
        except Exception:
            logger.warning("SYNC STATS: the bindings read failed (%s)", game, exc_info=True)
            profiles = []
        if not profiles:
            await interaction.followup.send(
                await reply(interaction, "sync_stats.skipped", game=game), ephemeral=True
            )
            return
        result = await sync_game_stats(game, profiles)
        if result.get("ok"):
            await interaction.followup.send(
                await reply(
                    interaction,
                    "sync_stats.done",
                    game=game,
                    accounts=int(result.get("synced", 0)),
                    histories=int(result.get("histories", 0)),
                ),
                ephemeral=True,
            )
        else:
            await interaction.followup.send(
                await reply(
                    interaction,
                    "sync_stats.error",
                    game=game,
                    error=str(result.get("error", ""))[:150],
                ),
                ephemeral=True,
            )

    async def callback(self, interaction: discord.Interaction) -> None:
        """Guard per scope, then the game's direct run or the global modal."""
        if self.scope.kind == "player":
            # the player scope's gate: the displayed player himself or
            # a BOT_ADMINS operator (the guard answers the refusal)
            from botforge.discord.home import _player_menu_guard

            if not await _player_menu_guard(interaction, self.scope.target):
                return
        elif str(interaction.user.id) not in _bot_admin_ids(interaction):
            await interaction.response.send_message(
                await reply(interaction, "sync_stats.denied"), ephemeral=True
            )
            return
        if self.scope.kind in ("player", "guild"):
            # GAME-SCOPED: the click runs the game's sync directly -
            # never a game picker (owner 2026-12-02)
            await self._run_guarded(interaction)
            return
        await interaction.response.send_modal(
            SyncStatsModal(
                await tr(interaction, "ui.sync_stats.modal_title", "Player stats sync"),
                await tr(interaction, "ui.sync_stats.games_label", "Games to sync"),
                await game_sync_options(),
                self.scope,
            )
        )


def register_sync_stats_items(bot: discord.Client) -> None:
    """Register the generic sync's ONE dynamic item (boot-time)."""
    bot.add_dynamic_items(SyncStatsButton)


__all__ = [
    "BUTTON_LABEL_KEY",
    "SyncScope",
    "SyncStatsButton",
    "SyncStatsModal",
    "game_sync_options",
    "register_sync_stats_items",
    "sync_game_stats",
]
