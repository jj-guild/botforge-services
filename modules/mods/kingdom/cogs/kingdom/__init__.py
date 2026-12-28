"""The kingdom mod's cog package (§7 cogs) — the mod's Discord layer.

Lifecycle hooks (all optional, all idempotent — see
botforge.core.services.mod_entrypoint): the core calls ``register`` at
bot build time, ``setup_hook`` after a restart to re-register persistent
UI, ``close`` on shutdown. Hooks degrade quietly when their stack
(Mongo, Redis, providers) is not configured.
"""

from __future__ import annotations

from typing import Any

import discord


def register(bot: Any, config: Any) -> None:
    """Wire the cog onto the bot: commands, pins, dynamic items."""
    from botforge.discord.static_pins import StaticPinnedView, register_static_pin
    from botforge.discord.ui.panels_provisioning import stored_channel_id

    from .panel import build_attack_panel, remember_bot

    remember_bot(bot)

    # #381 ruling 3: the mod DECLARES its ephemeral navigation mode
    # (the seam owns the plumbing — idempotent with the import-time one).
    from .common import _declare_window_mode

    _declare_window_mode()

    async def _resolve_channel(guild_id: str) -> str:
        return await stored_channel_id(guild_id, "mod/kingdom", "attack") or ""

    register_static_pin(
        StaticPinnedView(
            key="panel:mod:kingdom:attack",
            mark_suffix="panel:mod:kingdom:attack",
            resolve_channel=_resolve_channel,
            build_layout=build_attack_panel,
            registry=getattr(bot, "message_registry", None),
            scope="mod/kingdom",
        )
    )


    # pins-fusion-v1 (Drasah 20/11): the validation dashboard is ONE pin.
    # The candidates + validation twin specs fought over the same salon
    # and builder, un-pinning each other's message forever (the
    # designer's duplicated « Validation des royaumes »). The surviving
    # spec keeps the layout's own view id (VALIDATION_VIEW_KEY, declared
    # in views.yaml) and carries legacy_key so a guild that only ever
    # knew the candidates registry entry converges by EDIT-IN-PLACE; the
    # orphan candidates message is swept by legacy_pins.
    from .validation import build_validation_panel

    async def _resolve_realms_channel(guild_id: str) -> str:
        return await stored_channel_id(guild_id, "mod/kingdom", "realms") or ""

    register_static_pin(
        StaticPinnedView(
            key="panel:mod:kingdom:validation",
            mark_suffix="panel:mod:kingdom:validation",
            legacy_key="panel:mod:kingdom:candidates",
            resolve_channel=_resolve_realms_channel,
            build_layout=build_validation_panel,
            registry=getattr(bot, "message_registry", None),
            scope="mod/kingdom",
        )
    )

    # #339 (console ops): the mod's ops ride the platform console
    # (relaunch/reset/clock — the registry's three gates guard them).
    from .console import register_console_actions

    register_console_actions()

    # postuler-hybride-v1 (Drasah 18/11): the PLAYERS' enrollment door —
    # the golden Postuler panel pinned in the public « apply » salon
    # (the Conscription group); its single button opens the adaptive
    # window (account → season → withdraw), the engine stays the
    # platform's.
    from .apply_flow import APPLY_VIEW_KEY, REGISTER_VIEW_KEY, build_apply_panel, build_register_panel
    from .registration_gate import subscribe_profile_gate

    async def _resolve_apply_channel(guild_id: str) -> str:
        return await stored_channel_id(guild_id, "mod/kingdom", "apply") or ""

    register_static_pin(
        StaticPinnedView(
            key=APPLY_VIEW_KEY,
            mark_suffix=APPLY_VIEW_KEY,
            resolve_channel=_resolve_apply_channel,
            build_layout=build_apply_panel,
            registry=getattr(bot, "message_registry", None),
            scope="mod/kingdom",
        )
    )

    # salon-parcours-v2 (Drasah 18/11): the parcours' FIRST door —
    # the public « register » salon carries the s'enregistrer poster (ONE
    # CTA: the platform's official profile route). The Postuler salon
    # above stays gated to the registered players (the access role is
    # granted by the profile.bound event — registration_gate).
    async def _resolve_register_channel(guild_id: str) -> str:
        return await stored_channel_id(guild_id, "mod/kingdom", "register") or ""

    register_static_pin(
        StaticPinnedView(
            key=REGISTER_VIEW_KEY,
            mark_suffix=REGISTER_VIEW_KEY,
            resolve_channel=_resolve_register_channel,
            build_layout=build_register_panel,
            registry=getattr(bot, "message_registry", None),
            scope="mod/kingdom",
        )
    )

    # conscription-4-salons (Drasah 20/11): the lords' desk pin — salon 3
    # of the parcours (the PEOPLE, admin only). The refresher's pass
    # re-ensures it like every mod pin (pins-heal-v1).
    # register-crash-v1 (Drasah 20/11): the import lives ABOVE its first
    # use — an import placed below made the name function-local and
    # register() died on UnboundLocalError, silently unregistering EVERY
    # pin declared after it (console, time-machine, distributor, market,
    # validation) → the admin salons stayed empty forever.
    from .settings_panel import build_seigneurerie_panel, build_settings_panel

    async def _resolve_seigneurerie_channel(guild_id: str) -> str:
        return await stored_channel_id(guild_id, "mod/kingdom", "seigneurerie") or ""

    register_static_pin(
        StaticPinnedView(
            key="panel:mod:kingdom:seigneurerie",
            mark_suffix="panel:mod:kingdom:seigneurerie",
            resolve_channel=_resolve_seigneurerie_channel,
            build_layout=build_seigneurerie_panel,
            registry=getattr(bot, "message_registry", None),
            scope="mod/kingdom",
        )
    )

    # console-fr-v1 (Drasah 19/11): the admin console ALSO pins in its
    # OWN declared settings salon (Admin > Paramètres) — the same
    # restart-proof buttons, the ephemeral SDK window stays. The pin
    # carries its own view id so the registry keeps two surfaces.
    async def _resolve_settings_channel(guild_id: str) -> str:
        """The settings salon, by stored id FIRST, declared name last.

        settings-pin-fallback-v1 (Drasah 20/11): the migrated guild's
        stored tree id may miss the salon (a pre-key provisioning, a
        drifted id) — the pin then NEVER lands and Admin > Paramètres
        stays EMPTY. The last-chance fallback scans the guild for the
        declared salon's literal name (fr and en renders) so the
        console panel always finds its home; the provisioning keeps
        owning the canonical ids.
        """
        stored = await stored_channel_id(guild_id, "mod/kingdom", "console")
        if stored:
            return stored
        from .common import channel_id_by_flattened_name

        # the new « console » render first, then the legacy « paramètres » /
        # « settings » renders for guilds not yet re-provisioned
        return channel_id_by_flattened_name(bot, guild_id, ("console", "parametres", "settings"))

    register_static_pin(
        StaticPinnedView(
            key="panel:mod:kingdom:console",
            mark_suffix="panel:mod:kingdom:console",
            resolve_channel=_resolve_settings_channel,
            build_layout=build_settings_panel,
            registry=getattr(bot, "message_registry", None),
            scope="mod/kingdom",
            # live-pin-v1 (Drasah 21/11): the cockpit derives from MUTABLE
            # state (phase, régie switches, pending counts) — the pin is
            # re-rendered after every console gesture and by the 5-minute
            # surface pass, never left a stale snapshot.
            live=True,
        )
    )

    # machine-temps-v3 (Drasah 19/11): the ⏱️ machine à temps cockpit —
    # the game clock, the switches, the snapshots — pinned in the
    # declared time_machine salon, next to the ephemeral windows.
    from .time_machine import build_time_machine_panel

    async def _resolve_time_machine_channel(guild_id: str) -> str:
        return await stored_channel_id(guild_id, "mod/kingdom", "time_machine") or ""

    register_static_pin(
        StaticPinnedView(
            key="panel:mod:kingdom:time-machine",
            mark_suffix="panel:mod:kingdom:time-machine",
            resolve_channel=_resolve_time_machine_channel,
            build_layout=build_time_machine_panel,
            registry=getattr(bot, "message_registry", None),
            scope="mod/kingdom",
        )
    )

    # eglise-v1 (Drasah 02/12): l'⛪ église — le clocher de la saison.
    # UN pin vivant, AUCUNE cloche : la frise (Avant/Maintenant/Après)
    # lit le calendrier de la config et se retourne à chaque bascule
    # (live=True — geste + passe 5 min, fingerprint anti-429).
    from .church import build_church_panel

    async def _resolve_church_channel(guild_id: str) -> str:
        return await stored_channel_id(guild_id, "mod/kingdom", "church") or ""

    register_static_pin(
        StaticPinnedView(
            key="panel:mod:kingdom:church",
            mark_suffix="panel:mod:kingdom:church",
            resolve_channel=_resolve_church_channel,
            build_layout=build_church_panel,
            registry=getattr(bot, "message_registry", None),
            scope="mod/kingdom",
            live=True,
        )
    )

    # distributeur-v1 (Drasah 19/11): the 🎁 distributeur — the test
    # injector pinned in the declared distributor salon (create/remove
    # the test kingdom, hand kingdoms points/territories/civilizations).
    from .distributor import build_distributor_panel

    async def _resolve_distributor_channel(guild_id: str) -> str:
        return await stored_channel_id(guild_id, "mod/kingdom", "distributor") or ""

    register_static_pin(
        StaticPinnedView(
            key="panel:mod:kingdom:distributor",
            mark_suffix="panel:mod:kingdom:distributor",
            resolve_channel=_resolve_distributor_channel,
            build_layout=build_distributor_panel,
            registry=getattr(bot, "message_registry", None),
            scope="mod/kingdom",
        )
    )

    # (the realms validation pin lives at the top — pins-fusion-v1; the
    # old candidates twin spec is gone, its message swept by legacy_pins)

    # marché entry pin (ported from the reference panel:marche)
    from .market import build_market_panel

    async def _resolve_market_channel(guild_id: str) -> str:
        return await stored_channel_id(guild_id, "mod/kingdom", "market") or ""

    register_static_pin(
        StaticPinnedView(
            key="panel:mod:kingdom:market",
            mark_suffix="panel:mod:kingdom:market",
            resolve_channel=_resolve_market_channel,
            build_layout=build_market_panel,
            registry=getattr(bot, "message_registry", None),
            scope="mod/kingdom",
        )
    )

    # Affaire 39 (branchement, Drasah 26/11) : le 📜 Scriptorium et la
    # 🍺 Taverne étaient DÉCLARÉS dans conf/mod.yaml mais leurs salons
    # restaient vides — les surfaces vivaient dans la référence
    # (scriptorium + tavern panel). Même seam static-pin, jamais d'envoi
    # ad hoc : un re-provisioning converge sans duplication.
    from .scriptorium import build_scriptorium_panel

    async def _resolve_scriptorium_channel(guild_id: str) -> str:
        return await stored_channel_id(guild_id, "mod/kingdom", "scriptorium") or ""

    register_static_pin(
        StaticPinnedView(
            key="panel:mod:kingdom:scriptorium",
            mark_suffix="panel:mod:kingdom:scriptorium",
            resolve_channel=_resolve_scriptorium_channel,
            build_layout=build_scriptorium_panel,
            registry=getattr(bot, "message_registry", None),
            scope="mod/kingdom",
        )
    )

    from .tavern import build_tavern_panel

    async def _resolve_tavern_channel(guild_id: str) -> str:
        return await stored_channel_id(guild_id, "mod/kingdom", "tavern") or ""

    register_static_pin(
        StaticPinnedView(
            key="panel:mod:kingdom:tavern:pin",
            mark_suffix="panel:mod:kingdom:tavern:pin",
            resolve_channel=_resolve_tavern_channel,
            build_layout=build_tavern_panel,
            registry=getattr(bot, "message_registry", None),
            scope="mod/kingdom",
        )
    )

    # taverne-immersion-v1 (Drasah 20/12) : l'INTÉRIEUR physique — le pin
    # du comptoir (l'art du tenancier, les boissons, la porte de sortie)
    # et le pin du stand « Le mercenaire » (l'ancien soudoyeur renommé).
    # Même seam static-pin : la catégorie ne vit que pour les porteurs du
    # rôle tavern_inside (la bande déclarée).
    from .tavern import build_comptoir_panel, build_mercenaire_panel

    async def _resolve_comptoir_channel(guild_id: str) -> str:
        return await stored_channel_id(guild_id, "mod/kingdom", "comptoir") or ""

    register_static_pin(
        StaticPinnedView(
            key="panel:mod:kingdom:tavern:comptoir",
            mark_suffix="panel:mod:kingdom:tavern:comptoir",
            resolve_channel=_resolve_comptoir_channel,
            build_layout=build_comptoir_panel,
            registry=getattr(bot, "message_registry", None),
            scope="mod/kingdom",
        )
    )

    async def _resolve_mercenaire_channel(guild_id: str) -> str:
        return await stored_channel_id(guild_id, "mod/kingdom", "mercenaire") or ""

    register_static_pin(
        StaticPinnedView(
            key="panel:mod:kingdom:mercenaire:pin",
            mark_suffix="panel:mod:kingdom:mercenaire:pin",
            resolve_channel=_resolve_mercenaire_channel,
            build_layout=build_mercenaire_panel,
            registry=getattr(bot, "message_registry", None),
            scope="mod/kingdom",
        )
    )

    # vitrine-v1 (Drasah 26/11, tranche 44) : le 🏛️ Panthéon — le salon
    # vitrine des saisons (score d'un coup d'œil + palmarès, historique,
    # chronique). Même seam static-pin : un re-provisioning converge.
    from .pantheon import build_pantheon_panel

    async def _resolve_pantheon_channel(guild_id: str) -> str:
        return await stored_channel_id(guild_id, "mod/kingdom", "pantheon") or ""

    register_static_pin(
        StaticPinnedView(
            key="panel:mod:kingdom:pantheon",
            mark_suffix="panel:mod:kingdom:pantheon",
            resolve_channel=_resolve_pantheon_channel,
            build_layout=build_pantheon_panel,
            registry=getattr(bot, "message_registry", None),
            scope="mod/kingdom",
        )
    )

    # panthéon-manuel-v1 (Drasah 26/11) : le salon vitrine est MANUEL —
    # au boot, si le panthéon n'existe pas encore, l'organisateur est
    # prévenu DANS LES LOGS : il le crée depuis l'atelier puis le
    # positionne à la main (le branchement suit l'id stocké).
    async def _pantheon_boot_notice() -> None:
        import asyncio
        import logging

        boot_logger = logging.getLogger("kingdom.pantheon")
        try:
            await asyncio.wait_for(bot.wait_until_ready(), timeout=180)
        except Exception:
            return
        for guild in getattr(bot, "guilds", ()) or ():
            try:
                stored = await stored_channel_id(str(guild.id), "mod/kingdom", "pantheon")
            except Exception:
                stored = None
            if not stored or not str(stored).isdigit() or guild.get_channel(int(stored)) is None:
                boot_logger.warning(
                    "kingdom: le salon 🏛️ panthéon n'est pas encore créé sur %s — "
                    "l'organisateur doit le créer depuis l'atelier "
                    "(🛠️ Paramètres → 🏛️ Ajouter Panthéon), puis le glisser où il veut "
                    "(il naît tout en haut, hors catégorie)",
                    getattr(guild, "name", guild.id),
                )

    import asyncio

    try:
        asyncio.get_running_loop().create_task(_pantheon_boot_notice())
    except RuntimeError:
        pass

    # the salon gate's subscription (profile.bound → the access role):
    # idempotent (the sink keeps one handler reference per bot)
    subscribe_profile_gate(bot)

    # epic #412 T1: the kingdom admin console — the 12 season-management
    # operations as ONE ephemeral window (no settings salon, no pin). The
    # SDK injects the Console button on menu:mod:kingdom:admin because the
    # mod declares panel:mod:kingdom:admin:console; the router lands here.
    from botforge.discord.views_routing import wire_view

    from .common import open_unique_ephemeral
    from .settings_panel import CONSOLE_VIEW_KEY, _panel_guard, build_settings_panel

    async def _open_kingdom_console(interaction: discord.Interaction) -> None:
        if not await _panel_guard(interaction):
            return
        view = await build_settings_panel(str(interaction.guild_id or ""))
        await open_unique_ephemeral(interaction, view=view)

    wire_view(CONSOLE_VIEW_KEY, _open_kingdom_console)


def setup_hook(bot: Any) -> None:
    """Re-register persistent UI after a restart (dynamic items)."""
    from .alliances import AlliancesButton
    from .apply_flow import KingdomApplyOpenButton, KingdomPostulerButton
    from .battle import (
        DisputeChoiceSelect,
        DisputeConfirmButton,
        DraftViewButton,
        RoomReadyButton,
        RoomResultButton,
        RoomUrlButton,
    )
    from .camp_beta import camp_dynamic_items
    from .card_activation import card_activation_dynamic_items
    from .church import church_dynamic_items
    from .common import KingdomWindowBackButton, KingdomWindowCloseButton
    from .console import KingdomClockButton, KingdomRelaunchButton, KingdomResetButton
    from .decisions import decisions_dynamic_items
    from .exploration import exploration_dynamic_items
    from .ffa import ffa_dynamic_items
    from .delta import delta_dynamic_items
    from .distributor import distributor_dynamic_items
    from .ffa import FFAJoinButton
    from .lieux import lieux_dynamic_items
    from .market import (
        ChamberButton,
        MarketBuyButton,
        MarketCancelButton,
        MarketItemButton,
    )
    from .marry import MarryButton
    from .pantheon import pantheon_dynamic_items
    from .panel import (
        CancelButton,
        DeclareButton,
        DefendButton,
        HistoryButton,
        InfoButton,
        JoinButton,
        TrackedContinueButton,
    )
    from .pickban import (
        PickBanModifyButton,
        PickBanSelect,
        PickBanValidateButton,
        SabotageOpenButton,
        SabotagePassButton,
    )
    from .plan import PlanButton, PlanCancelButton
    from .realm_content import realm_content_dynamic_items
    from .realms import realm_dynamic_items
    from .settings_panel import (
        KingdomRegieFormatButton,
        KingdomRegieParcoursButton,
        KingdomRegieRealmButton,
        KingdomRegieResetPlayerButton,
        KingdomRegieResetPlayerConfirmButton,
        KingdomRegieResetPlayersButton,
        KingdomRegieSwitchButton,
        KingdomRoyaumesPageButton,
        KingdomSettingsNavButton,
        SeasonCloseButton,
        SettingsActionButton,
    )
    from .scriptorium import ScriptoriumRubricButton
    from .tavern import (
        MercenaryButton,
        TavernButton,
        TavernEnterButton,
        TavernExitButton,
        TavernInfoButton,
        TavernMenuButton,
        TavernPurseButton,
    )
    from .time_machine import machine_dynamic_items
    from .voliere import voliere_dynamic_items
    from .validation import (
        ValidationArchiveButton,
        ValidationCrownButton,
        ValidationDecisionButton,
        ValidationDeleteButton,
        ValidationEjectButton,
        ValidationRealmEntryButton,
    )

    for item in (
        DeclareButton,
        TrackedContinueButton,
        HistoryButton,
        InfoButton,
        DefendButton,
        JoinButton,
        CancelButton,
        PickBanSelect,
        PickBanModifyButton,
        PickBanValidateButton,
        SabotageOpenButton,
        SabotagePassButton,
        DraftViewButton,
        RoomUrlButton,
        RoomReadyButton,
        RoomResultButton,
        DisputeChoiceSelect,
        DisputeConfirmButton,
        PlanButton,
        PlanCancelButton,
        MarryButton,
        AlliancesButton,
        MarketBuyButton,
        MarketCancelButton,
        MarketItemButton,
        ChamberButton,
        TavernButton,
        MercenaryButton,
        TavernMenuButton,
        TavernInfoButton,
        TavernPurseButton,
        ScriptoriumRubricButton,
        FFAJoinButton,
        KingdomRelaunchButton,
        KingdomResetButton,
        KingdomClockButton,
        ValidationDecisionButton,
        ValidationDeleteButton,
        ValidationCrownButton,
        ValidationEjectButton,
        ValidationRealmEntryButton,
        ValidationArchiveButton,
        KingdomApplyOpenButton,
        KingdomPostulerButton,
        SettingsActionButton,
        SeasonCloseButton,
        KingdomSettingsNavButton,
        KingdomRegieSwitchButton,
        KingdomRegieRealmButton,
        KingdomRegieParcoursButton,
        KingdomRegieResetPlayersButton,
        KingdomRegieResetPlayerButton,
        KingdomRegieResetPlayerConfirmButton,
        # formats-saison-v1 (Drasah 30/11) : le levier de format — SANS
        # cet enregistrement les clics arrivent (ACTION loggé) mais AUCUN
        # handler ne répond (l'incident live du 30/11 : boutons muets).
        KingdomRegieFormatButton,
        KingdomRoyaumesPageButton,
        KingdomWindowCloseButton,
        KingdomWindowBackButton,
        *decisions_dynamic_items(),
        *exploration_dynamic_items(),
        *ffa_dynamic_items(),
        *machine_dynamic_items(),
        *distributor_dynamic_items(),
        *camp_dynamic_items(),
        *delta_dynamic_items(),
        *realm_dynamic_items(),
        *card_activation_dynamic_items(),
        *lieux_dynamic_items(),
        *realm_content_dynamic_items(),
        *pantheon_dynamic_items(),
        *voliere_dynamic_items(),
        *church_dynamic_items(),
        TavernEnterButton,
        TavernExitButton,
    ):
        try:
            bot.add_dynamic_items(item)
        except Exception:  # noqa: S110 — idempotent across restarts
            pass

    # P4.1b tranche 2e: the attack phases loop (plans, reveals, DMs,
    # rooms, forfeits, scores) — the test journeys gate it off.
    import logging

    from .phases import start_attack_refresher

    _boot_logger = logging.getLogger("kingdom.boot")
    try:
        start_attack_refresher(bot)
    except Exception:  # a loop failure never blocks the boot
        # boot-verbeux-v1 (Drasah 24/11) : une boucle qui ne démarre pas
        # se VOIT — l'incident du hub fantôme venait d'un démarrage
        # gobé en silence : aucune boucle, aucun log, « comme si tout
        # allait bien ». Le boot ne cache plus jamais ce raté.
        _boot_logger.error(
            "kingdom: the attack refresher FAILED TO START — "
            "its guarantees are OFF until the next boot",
            exc_info=True,
        )

    # machine-temps-v4 (Drasah 20/11): the ⏱️ machine à temps pin
    # re-renders itself — « Panneau épinglé auto-mis à jour ».
    try:
        from .time_machine import start_machine_refresher

        start_machine_refresher(bot)
    except Exception:  # a loop failure never blocks the boot
        # boot-verbeux-v1 : idem — le refresher des pins guarantit la
        # guérison des hubs de royaumes ; s'il ne démarre pas, les
        # panneaux restent vides JUSQU'À un geste manuel. Jamais muet.
        _boot_logger.error(
            "kingdom: the pin/machine refresher FAILED TO START — "
            "hub and pin healing is OFF until the next boot",
            exc_info=True,
        )

    # dime-journaliere-v1 (Drasah 22/12): the daily +1 écu loop — the
    # economy's only income (5 to start, one a day).
    try:
        from .tavern import start_dime_refresher

        start_dime_refresher(bot)
    except Exception:
        _boot_logger.error(
            "kingdom: the daily dime refresher FAILED TO START — "
            "the daily écu is OFF until the next boot",
            exc_info=True,
        )

    # The boot passes (epic #412): one pass per guild shortly after the
    # gateway is ready — the pins land (the Repair seam) and the mod's
    # declared surfaces exist on every served guild.
    try:
        import asyncio

        from .registration_gate import boot_reconcile
        from .selfheal import boot_self_heal

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop is not None:
            # boot passes ride tasks: discord.py 2.7 has no add_listener
            # and bot.event would override the core's on_ready
            loop.create_task(boot_reconcile(bot))
            loop.create_task(boot_self_heal(bot))
            # alliances-template-v1 (Drasah 29/11) : le boot applique
            # le template du JOUR aux panneaux 🏆 existants — un vieux
            # rendu ne survit jamais à un déploiement.
            from .realm_content import boot_refresh_alliance_panels

            loop.create_task(boot_refresh_alliance_panels(bot))
    except Exception:  # noqa: S110 — the self-heal never blocks the boot
        pass


def close(bot: Any) -> None:
    """Stop the mod's background tasks (best-effort)."""
