"""The pin marks read the components tree, the fingerprint ignores the stamp.

The pinned-view mark lives in the footer line; a Components-V2 message
carries it in a TextDisplay, never in ``content`` — the mark reader
walks the tree (the mod's realm-sheet lesson, ported to the platform).
The layout fingerprint freezes the footer's render stamp: it is
metadata, never identity — a stamp that votes would flip the hash at
every render and the pin would never converge.
"""

from __future__ import annotations

from typing import Any

import discord
import pytest

from botforge.discord.pinned_marks import is_pinned_view
from botforge.discord.static_pins import _layout_fingerprint


class _Display:
    def __init__(self, content: str) -> None:
        self.content = content


class _Tree:
    def __init__(self, *children: Any) -> None:
        self.children = list(children)


class _Message:
    def __init__(self, content: str = "", components: list[Any] | None = None) -> None:
        self.content = content
        self.components = components or []


class TestIsPinnedView:
    def test_the_mark_in_plain_content_is_seen(self) -> None:
        assert is_pinned_view(_Message(content="-# `view:mod:kingdom:home` — <t:1:R>"))

    def test_the_mark_in_the_components_tree_is_seen(self) -> None:
        message = _Message(
            components=[_Tree(_Display("# Le menu"), _Display("-# `view:kingdom:home` — <t:1:R>"))]
        )
        assert is_pinned_view(message)

    def test_a_message_without_the_mark_is_free(self) -> None:
        message = _Message(components=[_Tree(_Display("un panneau joueur"))])
        assert not is_pinned_view(message)


class TestLayoutFingerprint:
    def _footer(self, epoch: int) -> discord.ui.LayoutView:
        view = discord.ui.LayoutView(timeout=None)
        view.add_item(discord.ui.TextDisplay("# Menu"))
        view.add_item(discord.ui.TextDisplay(f"-# `view:kingdom:home` — <t:{epoch}:R>"))
        return view

    def test_the_footer_stamp_does_not_flip_the_fingerprint(self) -> None:
        first = _layout_fingerprint(self._footer(1000))
        second = _layout_fingerprint(self._footer(999999))
        assert first == second

    def test_a_state_change_still_flips_the_fingerprint(self) -> None:
        first = _layout_fingerprint(self._footer(1000))
        other = discord.ui.LayoutView(timeout=None)
        other.add_item(discord.ui.TextDisplay("# Menu modifié"))
        other.add_item(discord.ui.TextDisplay("-# `view:kingdom:home` — <t:1000:R>"))
        assert first != _layout_fingerprint(other)

    def test_the_view_id_still_votes(self) -> None:
        first = _layout_fingerprint(self._footer(1000))
        other = discord.ui.LayoutView(timeout=None)
        other.add_item(discord.ui.TextDisplay("# Menu"))
        other.add_item(discord.ui.TextDisplay("-# `view:mod:kingdom:home` — <t:1000:R>"))
        assert first != _layout_fingerprint(other)

    @pytest.mark.parametrize("style", ["F", "f", "D", "R"])
    def test_every_footer_style_is_neutralized(self, style: str) -> None:
        def stamped(epoch: int) -> discord.ui.LayoutView:
            view = discord.ui.LayoutView(timeout=None)
            view.add_item(discord.ui.TextDisplay("# Menu"))
            view.add_item(discord.ui.TextDisplay(f"-# `view:kingdom:home` — <t:{epoch}:{style}>"))
            return view

        assert _layout_fingerprint(stamped(1000)) == _layout_fingerprint(stamped(999999))

    def test_a_live_deadline_outside_the_footer_keeps_its_vote(self) -> None:
        first = discord.ui.LayoutView(timeout=None)
        first.add_item(discord.ui.TextDisplay("Fin <t:1700000000:R>"))
        first.add_item(discord.ui.TextDisplay("-# `view:kingdom:home` — <t:1000:R>"))
        second = discord.ui.LayoutView(timeout=None)
        second.add_item(discord.ui.TextDisplay("Fin <t:1800000000:R>"))
        second.add_item(discord.ui.TextDisplay("-# `view:kingdom:home` — <t:1000:R>"))
        assert _layout_fingerprint(first) != _layout_fingerprint(second)
