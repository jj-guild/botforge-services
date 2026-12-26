"""Regression tests for in-place lieu navigation from ephemeral windows."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest


def _interaction(*, ephemeral: bool) -> Any:
    return SimpleNamespace(
        message=SimpleNamespace(flags=SimpleNamespace(ephemeral=ephemeral)),
        response=SimpleNamespace(defer=AsyncMock()),
        followup=SimpleNamespace(send=AsyncMock()),
        edit_original_response=AsyncMock(),
        locale="fr",
        user=SimpleNamespace(id="1"),
    )


def _patch_conseil_window(
    monkeypatch: pytest.MonkeyPatch,
    view: Any,
    files: list[Any],
) -> None:
    import botforge.mods.kingdom.cogs.kingdom.lieux as lieux

    async def fake_resolve(interaction: Any, strings: dict[str, str]) -> tuple[Any, Any, Any]:
        return (object(), object(), object())

    async def fake_state(stack: Any, kingdom: Any) -> dict[str, Any]:
        return {}

    async def fake_window(
        interaction: Any,
        strings: dict[str, str],
        lord: Any,
        kingdom: Any,
        state: dict[str, Any],
    ) -> tuple[Any, list[Any]]:
        return (view, files)

    monkeypatch.setattr(lieux, "_lord_kingdom_of", fake_resolve)
    monkeypatch.setattr(lieux, "_gather_state", fake_state)
    monkeypatch.setattr(lieux, "_conseil_window", fake_window)


@pytest.mark.asyncio
async def test_ephemeral_lieu_navigation_edits_in_place_with_its_files(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import botforge.mods.kingdom.cogs.kingdom.lieux as lieux

    view = object()
    files = [object()]
    _patch_conseil_window(monkeypatch, view, files)
    interaction = _interaction(ephemeral=True)

    await lieux._open_lieu(interaction, "conseil")

    interaction.response.defer.assert_awaited_once_with(ephemeral=True)
    interaction.edit_original_response.assert_awaited_once_with(
        content=None,
        attachments=files,
        view=view,
    )
    interaction.followup.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_non_ephemeral_lieu_navigation_keeps_the_unique_window_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import botforge.mods.kingdom.cogs.kingdom.lieux as lieux

    view = object()
    files = [object()]
    _patch_conseil_window(monkeypatch, view, files)
    opened = AsyncMock()
    monkeypatch.setattr(lieux, "open_unique_ephemeral", opened)
    interaction = _interaction(ephemeral=False)

    await lieux._open_lieu(interaction, "conseil")

    opened.assert_awaited_once_with(interaction, view=view, files=files)
    interaction.edit_original_response.assert_not_awaited()
    interaction.followup.send.assert_not_awaited()
