"""Reusable card-activation confirmation windows (Pasatho Patch v1).

The view is only the Discord surface. Stock checks and effects stay in the
existing engine seams. A Régie switch can restore the legacy flow without a
redeploy, and every button is restart-proof.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Sequence

import discord

from botforge.mods.kingdom.errors import KingdomError

from .common import (
    locale_of,
    open_unique_ephemeral,
    surface,
    strings_for,
)
from .regie import regie_open

logger = logging.getLogger("kingdom.card_activation")

CARD_ACTIVATION_SWITCH = "card_activation_confirmation"
_CARD_SURFACE = "panel:mod:kingdom:card"
_PARENT_KINDS = frozenset({"remparts", "conseil", "comptes", "paroisse", "voliere"})
_PENDING: set[tuple[str, str, str]] = set()


async def card_activation_enabled(interaction: discord.Interaction) -> bool:
    """Read the live rollback switch; unset means the new flow is enabled."""
    return await regie_open(
        interaction.client,
        str(interaction.guild_id or ""),
        CARD_ACTIVATION_SWITCH,
    )


def card_activation_dynamic_items() -> tuple[Any, ...]:
    """Persistent buttons registered by the mod setup hook."""
    return (
        CardActivationApplyButton,
        CardActivationCancelButton,
        CardActivationBackButton,
    )


def _card_label(interaction: discord.Interaction, card: str) -> tuple[str, str]:
    from .market import _market_label

    strings = strings_for(interaction)
    emojis = dict(strings.get("market_ledger_emoji") or {})
    return str(emojis.get(card) or "🃏"), _market_label(card, strings)


def _card_media(interaction: discord.Interaction, card: str) -> list[Any]:
    from .marche_art import card_url

    url = card_url(card)
    if not url:
        return []
    return [discord.ui.MediaGallery(discord.MediaGalleryItem(media=url))]


async def _open_stacked_confirmation(
    interaction: discord.Interaction,
    *,
    card: str,
    parent: str,
    stock: int,
    details: Sequence[str],
    tags: Sequence[str] = (),
    target: str = "",
) -> None:
    """Keep the previous stacked view as a safe rendering fallback."""
    strings = strings_for(interaction)
    emoji, label = _card_label(interaction, card)
    title = label if label.startswith(emoji) else f"{emoji} {label}"
    lines = [f"## {title}"]
    if tags:
        lines.append(" · ".join(str(tag) for tag in tags))
    lines.extend(str(line) for line in details if line)
    lines.extend(["", f"**{strings['card_activation_stock']}** {int(stock)}"])
    if target:
        lines.append(str(target))
    lines.extend(["", str(strings["card_activation_confirm"])])

    view = surface(
        _CARD_SURFACE,
        *_card_media(interaction, card),
        discord.ui.Container(
            discord.ui.TextDisplay("\n".join(lines)),
            discord.ui.ActionRow(
                CardActivationApplyButton(
                    parent, card, str(strings["card_activation_apply"])
                ).item,
                CardActivationCancelButton(
                    parent, card, str(strings["card_activation_cancel"])
                ).item,
            ),
            accent_colour=discord.Colour.gold(),
        ),
    )
    await open_unique_ephemeral(interaction, view=view)


def _composite_title(label: str, card: str) -> str:
    """Remove leading emoji/markdown that Inter does not need to rasterize."""
    cleaned = re.sub(r"^[^\w]+", "", label, flags=re.UNICODE).strip()
    return cleaned or card.replace("_", " ")


async def open_card_confirmation(
    interaction: discord.Interaction,
    *,
    card: str,
    parent: str,
    stock: int,
    details: Sequence[str],
    tags: Sequence[str] = (),
    target: str = "",
    owned_label: str | None = None,
    question: str | None = None,
    muted_indexes: Sequence[int] = (),
    composite: bool = True,
) -> None:
    """Show the shared composite, or the stacked view when composite is off."""
    if not composite:
        await _open_stacked_confirmation(
            interaction,
            card=card,
            parent=parent,
            stock=stock,
            details=details,
            tags=tags,
            target=target,
        )
        return

    strings = strings_for(interaction)
    _emoji, label = _card_label(interaction, card)
    tag_offset = 1 if tags else 0
    composite_lines = [
        *([" · ".join(str(tag) for tag in tags)] if tags else []),
        *(str(line) for line in details if line),
        *([str(target)] if target else []),
    ]
    filename = f"{card}-activation.png"
    try:
        from .card_composite import card_composite_file

        attachment = await card_composite_file(
            card,
            title=_composite_title(label, card),
            lines=composite_lines,
            stock=stock,
            owned_label=owned_label or str(strings["card_activation_owned"]),
            question=question or str(strings["card_activation_confirm"]),
            muted_indexes=[index + tag_offset for index in muted_indexes],
            filename=filename,
        )
        if attachment is None:
            raise ValueError("card artwork unavailable")
        view = surface(
            _CARD_SURFACE,
            discord.ui.MediaGallery(
                discord.MediaGalleryItem(media=f"attachment://{filename}")
            ),
            discord.ui.Container(
                discord.ui.ActionRow(
                    CardActivationApplyButton(
                        parent, card, str(strings["card_activation_apply"])
                    ).item,
                    CardActivationCancelButton(
                        parent, card, str(strings["card_activation_cancel"])
                    ).item,
                ),
                accent_colour=discord.Colour.gold(),
            ),
        )
    except Exception:
        logger.warning(
            "kingdom: composite card rendering failed card=%s; using stacked fallback",
            card,
            exc_info=True,
        )
        await _open_stacked_confirmation(
            interaction,
            card=card,
            parent=parent,
            stock=stock,
            details=details,
            tags=tags,
            target=target,
        )
        return

    await open_unique_ephemeral(interaction, view=view, files=[attachment])


async def _return_to_parent(interaction: discord.Interaction, parent: str) -> None:
    if parent in _PARENT_KINDS:
        from . import lieux

        await lieux._open_lieu(interaction, parent)
        return
    await open_unique_ephemeral(
        interaction,
        content=strings_for(interaction)["card_activation_cancelled"],
    )


def _error_text(interaction: discord.Interaction, exc: Exception) -> str:
    strings = strings_for(interaction)
    if isinstance(exc, KingdomError):
        key = exc.user_key
        try:
            # KingdomError.user_key addresses the CORE catalog, not the
            # mod's settings catalog. Reuse the bot's shared MessageCatalog
            # so a stock/rush failure never falls back to its raw English
            # exception message.
            catalog = getattr(interaction.client, "messages", None)
            if catalog is None:
                from botforge.core.services.i18n import MessageCatalog

                config = getattr(interaction.client, "config", None)
                catalog = MessageCatalog(
                    str(getattr(config, "config_dir", "config")) or "config"
                )
            rendered = str(catalog.render(key, locale_of(interaction)))
            if rendered and rendered != key:
                return rendered
        except Exception:
            logger.debug("kingdom: card error catalog read failed", exc_info=True)
    return str(strings["card_activation_error"])


async def _send_activation_error(interaction: discord.Interaction, exc: Exception) -> None:
    try:
        await open_unique_ephemeral(interaction, content=_error_text(interaction, exc))
    except Exception:
        logger.warning("kingdom: card activation error note lost", exc_info=True)


async def _open_activation_result(
    interaction: discord.Interaction,
    *,
    parent: str,
    card: str,
    ai_before: int,
    ai_after: int,
    stock_after: int,
    leveled: bool,
    rush_active: bool,
) -> None:
    strings = strings_for(interaction)
    emoji, label = _card_label(interaction, card)
    lines = [
        f"## {strings['card_activation_success_title']}",
        f"{emoji} **{label}**",
        "",
        strings["card_activation_ai_result"].format(ai_before, ai_after),
        strings["card_activation_stock_result"].format(int(stock_after)),
    ]
    if not leveled:
        lines.append(str(strings["card_activation_cap_note"]))
    if rush_active:
        lines.append(str(strings["card_activation_rush_active"]))

    view = surface(
        _CARD_SURFACE,
        *_card_media(interaction, card),
        discord.ui.Container(
            discord.ui.TextDisplay("\n".join(lines)),
            discord.ui.ActionRow(
                CardActivationBackButton(
                    parent, str(strings["card_activation_back"])
                ).item
            ),
            accent_colour=discord.Colour.green(),
        ),
    )
    await open_unique_ephemeral(interaction, view=view)


async def _apply_confirmed(
    interaction: discord.Interaction,
    parent: str,
    card: str,
) -> None:
    """Re-resolve live state, then call the existing engine exactly once."""
    from . import lieux

    strings = strings_for(interaction)
    display_strings = lieux.lieux_strings(lieux._locale_of(interaction))
    lord, kingdom, stack = await lieux._lord_kingdom_of(interaction, display_strings)
    if lord is None or kingdom is None or stack is None:
        return

    if card != "jeu_d_armes":
        # Other cards keep their legacy path until their own pilot is enabled.
        from .market import _use_wizard

        await _use_wizard(interaction, stack, strings, card, kingdom)
        return

    before = await lieux._gather_state(stack, kingdom)
    ai_before, _before_name = lieux._ai_display(display_strings, before, kingdom)
    _level, leveled = await stack.economy.use_jeu_d_armes(
        str(kingdom.id),
        str(lord.id),
    )
    after = await lieux._gather_state(stack, kingdom)
    ai_after, _after_name = lieux._ai_display(display_strings, after, kingdom)
    purchases = dict(after.get("purchases") or {})
    stock_after = int(purchases.get("jeu_d_armes_stock", 0) or 0)
    rush_active = int(purchases.get(f"jeu_d_armes_rush:{lord.id}", 0) or 0) > 0
    await _open_activation_result(
        interaction,
        parent=parent,
        card=card,
        ai_before=ai_before,
        ai_after=ai_after,
        stock_after=stock_after,
        leveled=bool(leveled),
        rush_active=rush_active,
    )


class CardActivationApplyButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdoms:card:apply:(?P<parent>[a-z_]+):(?P<card>[a-z_]+)",
):
    """Apply only after live switch, stock and engine checks."""

    def __init__(self, parent: str, card: str, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                custom_id=f"kingdoms:card:apply:{parent}:{card}"[:100],
                style=discord.ButtonStyle.success,
            )
        )
        self.parent_kind = parent
        self.card = card

    @classmethod
    async def from_custom_id(cls, interaction, item, match, /):  # type: ignore[no-untyped-def]
        return cls(
            str(match["parent"]),
            str(match["card"]),
            str(strings_for(interaction)["card_activation_apply"]),
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        strings = strings_for(interaction)
        key = (
            str(interaction.guild_id or ""),
            str(interaction.user.id),
            self.card,
        )
        if key in _PENDING:
            await interaction.response.defer(ephemeral=True)
            await interaction.followup.send(
                str(strings["card_activation_pending"]),
                ephemeral=True,
            )
            return
        if not await card_activation_enabled(interaction):
            await open_unique_ephemeral(
                interaction,
                content=str(strings["card_activation_disabled"]),
            )
            return

        _PENDING.add(key)
        try:
            await interaction.response.defer(ephemeral=True)
            await _apply_confirmed(interaction, self.parent_kind, self.card)
        except Exception as exc:
            logger.warning(
                "kingdom: card activation failed card=%s parent=%s",
                self.card,
                self.parent_kind,
                exc_info=True,
            )
            await _send_activation_error(interaction, exc)
        finally:
            _PENDING.discard(key)


class CardActivationCancelButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdoms:card:cancel:(?P<parent>[a-z_]+):(?P<card>[a-z_]+)",
):
    """Return to the parent without calling an engine."""

    def __init__(self, parent: str, card: str, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                custom_id=f"kingdoms:card:cancel:{parent}:{card}"[:100],
                style=discord.ButtonStyle.danger,
            )
        )
        self.parent_kind = parent
        self.card = card

    @classmethod
    async def from_custom_id(cls, interaction, item, match, /):  # type: ignore[no-untyped-def]
        return cls(
            str(match["parent"]),
            str(match["card"]),
            str(strings_for(interaction)["card_activation_cancel"]),
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await _return_to_parent(interaction, self.parent_kind)


class CardActivationBackButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdoms:card:back:(?P<parent>[a-z_]+)",
):
    """Reopen a fresh parent view after the result."""

    def __init__(self, parent: str, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                custom_id=f"kingdoms:card:back:{parent}"[:100],
                style=discord.ButtonStyle.primary,
            )
        )
        self.parent_kind = parent

    @classmethod
    async def from_custom_id(cls, interaction, item, match, /):  # type: ignore[no-untyped-def]
        return cls(
            str(match["parent"]),
            str(strings_for(interaction)["card_activation_back"]),
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await _return_to_parent(interaction, self.parent_kind)


__all__ = [
    "CARD_ACTIVATION_SWITCH",
    "CardActivationApplyButton",
    "CardActivationBackButton",
    "CardActivationCancelButton",
    "card_activation_dynamic_items",
    "card_activation_enabled",
    "open_card_confirmation",
]
