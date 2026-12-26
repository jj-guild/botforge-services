"""Regression tests for the objectives and realm-home navigation pilot."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import discord
import pytest


def _interaction() -> Any:
    return SimpleNamespace(
        user=SimpleNamespace(id="user-1"),
        locale="fr",
        guild=None,
        guild_id="guild-1",
        message=SimpleNamespace(flags=SimpleNamespace(ephemeral=True)),
        response=SimpleNamespace(
            defer=AsyncMock(),
            edit_message=AsyncMock(),
            is_done=lambda: False,
        ),
        followup=SimpleNamespace(send=AsyncMock()),
    )


def _flatten(value: Any):
    if isinstance(value, dict):
        yield value
        for key in ("components", "children"):
            for child in value.get(key, []) or []:
                yield from _flatten(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _flatten(child)


def _components(view: Any) -> list[dict[str, Any]]:
    return list(_flatten(view.to_components()))


def _custom_ids(view: Any) -> list[str]:
    return [
        str(component.get("custom_id", ""))
        for component in _components(view)
        if component.get("custom_id")
    ]


def _kingdom_stack() -> tuple[Any, Any]:
    own = SimpleNamespace(
        id="own",
        slug="blanc",
        name="Blanc",
        is_gaia=False,
        council_objectives={},
    )
    hen = SimpleNamespace(id="hen", slug="hen", name="HEN", is_gaia=False)

    class _Kingdoms:
        async def kingdoms(self) -> list[Any]:
            return [own, hen]

    stack = SimpleNamespace(
        kingdoms=_Kingdoms(),
        config=SimpleNamespace(maps=(), civilizations=()),
    )
    return own, stack


def _patch_objective_stack(monkeypatch: pytest.MonkeyPatch, kingdom: Any, stack: Any) -> None:
    import botforge.mods.kingdom.cogs.kingdom.lieux as lieux

    async def fake_resolve(interaction: Any, strings: dict[str, str]) -> tuple[Any, Any, Any]:
        return (SimpleNamespace(), kingdom, stack)

    monkeypatch.setattr(lieux, "wiring", lambda: stack)
    monkeypatch.setattr(lieux, "_lord_kingdom_of", fake_resolve)
    lieux._OBJECTIF_STAGING.clear()
    lieux._OBJECTIF_REVEAL.clear()
    lieux._OBJECTIF_PAGES.update({"target_territory": 0, "target_alliance": 0})


@pytest.mark.asyncio
async def test_objective_pick_replaces_the_question_with_the_choice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import botforge.mods.kingdom.cogs.kingdom.lieux as lieux

    kingdom, stack = _kingdom_stack()
    _patch_objective_stack(monkeypatch, kingdom, stack)
    interaction = _interaction()
    select = SimpleNamespace(kind="target_kingdom", item=SimpleNamespace(values=["hen"]))

    await lieux.LieuxObjectifSelect.callback(select, interaction)

    interaction.response.edit_message.assert_awaited_once()
    view = interaction.response.edit_message.await_args.kwargs["view"]
    ids = _custom_ids(view)
    assert "kingdoms:lieux:objectif:modify:target_kingdom" in ids
    assert "kingdoms:lieux:objectif:pick:target_kingdom:0" not in ids
    assert "kingdom:window:back:conseil:blanc" in ids
    modify = next(
        component
        for component in _components(view)
        if component.get("custom_id") == "kingdoms:lieux:objectif:modify:target_kingdom"
    )
    assert "HEN" in str(modify.get("label", ""))
    assert "Royaume" in str(modify.get("label", ""))
    assert lieux._OBJECTIF_STAGING["user-1"]["target_kingdom"] == "hen"
    assert lieux._OBJECTIF_STAGING["user-1"]["target_kingdom_label"] == "HEN"


@pytest.mark.asyncio
async def test_objective_modify_reopens_the_select_with_the_current_choice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import botforge.mods.kingdom.cogs.kingdom.lieux as lieux

    kingdom, stack = _kingdom_stack()
    _patch_objective_stack(monkeypatch, kingdom, stack)
    lieux._OBJECTIF_STAGING["user-1"] = {
        "target_kingdom": "hen",
        "target_kingdom_label": "HEN",
    }
    lieux._OBJECTIF_REVEAL["user-1"] = {"target_kingdom"}
    interaction = _interaction()

    view = await lieux._objectif_picker_view(
        interaction, lieux.lieux_strings("fr"), kingdom
    )

    ids = _custom_ids(view)
    assert "kingdoms:lieux:objectif:pick:target_kingdom:0" in ids
    assert "kingdoms:lieux:objectif:modify:target_kingdom" not in ids
    select = next(
        component
        for component in _components(view)
        if component.get("custom_id") == "kingdoms:lieux:objectif:pick:target_kingdom:0"
    )
    chosen = next(
        option for option in select.get("options", []) if option.get("value") == "hen"
    )
    assert chosen.get("default") is True


@pytest.mark.asyncio
async def test_back_button_dispatches_to_the_captured_parent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import botforge.mods.kingdom.cogs.kingdom.common as common
    import botforge.mods.kingdom.cogs.kingdom.lieux as lieux
    import botforge.mods.kingdom.cogs.kingdom.realms as realms

    interaction = _interaction()
    open_home = AsyncMock()
    open_conseil = AsyncMock()
    monkeypatch.setattr(realms, "open_realm_home", open_home)
    monkeypatch.setattr(lieux, "_open_lieu", open_conseil)

    await common.KingdomWindowBackButton("← Retour", "home", "hen").callback(interaction)
    await common.KingdomWindowBackButton("← Retour", "conseil", "hen").callback(interaction)

    open_home.assert_awaited_once_with(interaction, "hen")
    open_conseil.assert_awaited_once_with(interaction, "conseil")

    restored = await common.KingdomWindowBackButton.from_custom_id(
        interaction,
        None,
        {"target": "home", "slug": "hen"},
    )
    assert restored.custom_id == "kingdom:window:back:home:hen"
    assert restored.item.label == "← Retour"


@pytest.mark.asyncio
async def test_open_unique_adds_back_then_close_without_leaking_route_kwargs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import botforge.discord.ui.ephemeral_windows as windows
    import botforge.mods.kingdom.cogs.kingdom.common as common

    opened = AsyncMock()
    monkeypatch.setattr(windows, "open_ephemeral_window", opened)
    monkeypatch.setattr(common, "_window_string", lambda interaction, key: "Fermer")
    interaction = _interaction()
    view = discord.ui.LayoutView()
    view.add_item(discord.ui.Container(discord.ui.TextDisplay("Pilot")))

    await common.open_unique_ephemeral(
        interaction,
        view=view,
        back_target="home",
        back_slug="hen",
        back_label="← Retour",
    )

    ids = _custom_ids(view)
    assert ids.index("kingdom:window:back:home:hen") < ids.index("kingdom:window:close")
    opened.assert_awaited_once()
    kwargs = opened.await_args.kwargs
    assert kwargs["ephemeral"] is True
    assert "back_target" not in kwargs
    assert "back_slug" not in kwargs
    assert "back_label" not in kwargs


@pytest.mark.asyncio
async def test_realm_nav_captures_home_as_parent(monkeypatch: pytest.MonkeyPatch) -> None:
    import botforge.mods.kingdom.cogs.kingdom.realms as realms

    realm = SimpleNamespace(
        king_id="user-1",
        slug="hen",
        member_ids=[],
        engagement=None,
    )
    view = discord.ui.LayoutView()
    view.add_item(discord.ui.Container(discord.ui.TextDisplay("Seigneurie")))

    async def fake_realm(interaction: Any, slug: str) -> Any:
        return realm

    async def fake_window(interaction: Any, realm: Any, strings: dict[str, str]) -> Any:
        return view

    opened = AsyncMock()
    monkeypatch.setattr(realms, "_realm_of", fake_realm)
    monkeypatch.setattr(realms, "seigneurie_window", fake_window)
    monkeypatch.setattr(realms, "open_unique_ephemeral", opened)
    interaction = _interaction()

    await realms.RealmNavButton("Seigneurie", "seigneurie", "hen").callback(interaction)

    kwargs = opened.await_args.kwargs
    assert kwargs["back_target"] == "home"
    assert kwargs["back_slug"] == "hen"
    assert kwargs["back_label"] == "← Retour"


@pytest.mark.asyncio
async def test_lieu_seigneurie_captures_conseil_as_parent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import botforge.mods.kingdom.cogs.kingdom.lieux as lieux
    import botforge.mods.kingdom.cogs.kingdom.realms as realms

    realm = SimpleNamespace(slug="hen")
    view = discord.ui.LayoutView()
    view.add_item(discord.ui.Container(discord.ui.TextDisplay("Seigneurie")))

    async def fake_shell(stack: Any, user_id: str) -> Any:
        return realm

    async def fake_window(interaction: Any, realm: Any, strings: dict[str, str]) -> Any:
        return view

    opened = AsyncMock()
    monkeypatch.setattr(lieux, "wiring", lambda: object())
    monkeypatch.setattr(lieux, "_shell_of", fake_shell)
    monkeypatch.setattr(realms, "seigneurie_window", fake_window)
    monkeypatch.setattr(lieux, "open_unique_ephemeral", opened)
    interaction = _interaction()

    await lieux.LieuxSeigneurieButton("Seigneurie").callback(interaction)

    kwargs = opened.await_args.kwargs
    assert kwargs["back_target"] == "conseil"
    assert kwargs["back_slug"] == "hen"
    assert kwargs["back_label"] == "← Retour"


def test_objective_modify_button_is_restart_proof_registered() -> None:
    import botforge.mods.kingdom.cogs.kingdom.lieux as lieux

    assert lieux.LieuxObjectifModifyButton in lieux.lieux_dynamic_items()
