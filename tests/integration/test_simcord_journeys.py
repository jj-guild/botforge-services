"""Behavioral (journey) tests on SimCord — botforge-services#2, #22, #24.

These tests drive the real discord.py machinery (command tree, dispatch,
converters, interaction lifecycle) against SimCord's in-memory virtual
Discord. Since botforge-services#12 the shared ``simcord_bot`` fixture (in
``tests/conftest.py``) builds the **real bot** through the production
factory ``create_bot``: journeys exercise the actual dispatch, command tree
and service wiring. Every user action goes through an actor, every
assertion targets observable state — never a command callback called
directly, never a token, never the network.
"""

from __future__ import annotations

from typing import Any

import discord
import pytest

CONFIRM_ID = "test:button:confirm"
IS_COMPONENTS_V2 = 1 << 15
TYPE_TEXT_DISPLAY = 10


@pytest.fixture(autouse=True)
def _fast_mongo(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Make a missing mongo fail fast, never block (hermetic journeys).

    The pinned-commit journeys job (infra deploy-env) runs WITHOUT mongo.
    The real-bot journeys build surfaces whose db reads are best-effort
    (locale, pin state) — they swallow their exception and fall back, but
    pymongo's default 30s server selection would blow simcord's 5s
    settle window first. A short timeout keeps the fallback instant; it
    is a no-op when a real mongo is up (ci.yml exports MONGO_URI).
    """
    monkeypatch.setenv(
        "MONGO_URI", "mongodb://127.0.0.1:27017/?serverSelectionTimeoutMS=100&connectTimeoutMS=100"
    )


def _walk(components):  # type: ignore[no-untyped-def]
    """Depth-first walk of a message component tree (wire dicts or objects)."""
    out: list[Any] = []
    for component in components or []:
        out.append(component)
        if isinstance(component, dict):
            out.extend(_walk(component.get("components", [])))
        else:
            out.extend(_walk(list(getattr(component, "children", []))))
    return out


def _iter_components(message: discord.Message):
    # type: ignore[no-untyped-def]
    """Yield every component of a message, flattening ActionRow wrappers.

    ``Message.components`` returns wire-model components
    (``discord.components.*``), not UI items (``discord.ui.*``): the same
    names live in both namespaces, so assertions use the wire classes.
    """
    for top in message.components or []:
        if isinstance(top, discord.components.ActionRow):
            yield from top.children
        else:
            yield top


class TestRealBotJourneys:
    """Journeys through the real bot built by create_bot (botforge-services#12)."""

    @pytest.mark.simcord(strict_sync=False)
    async def test_the_status_panel_rides_the_home_menu(self, simcord_env) -> None:  # type: ignore[no-untyped-def]
        guild = simcord_env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(simcord_env.create_user("alice"))

        # /home answers the declared menu — /status no longer registers
        # (owner 2026-12-01: only /home and /live-less /admin stay in the
        # command list; everything else rides the menus).
        menu_result = await alice.slash(channel, "home")
        assert menu_result.deferred, "the command acknowledges within the 3s window (defer)"
        assert menu_result.followups, "the home menu arrives through the followup"
        menu = menu_result.followups[-1]

        def _custom_id(component: Any) -> str:
            if isinstance(component, dict):
                return str(component.get("custom_id", ""))
            return str(getattr(component, "custom_id", "") or "")

        def _buttons(message: object) -> set[str]:
            return {
                _custom_id(c)
                for c in _walk(getattr(message, "components", []))
                if (c.get("type") if isinstance(c, dict) else c.type.value) == 2
            }

        assert "view:open:menu:admin" in _buttons(menu), "the home menu carries the admin button"
        admin = await alice.click(menu, custom_id="view:open:menu:admin")
        admin_menu = admin.followups[-1]
        assert "view:open:panel:status" in _buttons(admin_menu), "the admin menu carries the status button"

        result = await alice.click(admin_menu, custom_id="view:open:panel:status")

        assert result.deferred, "the panel acknowledges within the 3s window (defer)"
        assert result.followups, "the layout arrives through the followup"
        message = result.followups[-1]
        assert message.flags.value & IS_COMPONENTS_V2
        texts = [
            c["content"] if isinstance(c, dict) else c.content
            for c in _walk(message.components)
            if (c.get("type") if isinstance(c, dict) else c.type.value) == TYPE_TEXT_DISPLAY
        ]
        joined = "\n".join(texts)
        assert "— Deployment" in joined
        assert "BotForge" not in joined, "the project name never reaches users"
        assert "Uptime" in joined
        assert "panel:status" in joined, "the panel carries its view id footer"


class TestUIPatterns:
    """UI patterns (buttons, modals, Components V2) on the real bot's tree.

    These register ad-hoc commands on the real bot's command tree so the
    dispatch machinery, the tree and the wiring are the production ones;
    only the command bodies are test doubles (ADR-0009 patterns).
    """

    @pytest.fixture
    def simcord_bot(self, botforge_bot):  # type: ignore[no-untyped-def]
        tree = botforge_bot.tree

        @tree.command(name="panel")
        async def panel(interaction: discord.Interaction) -> None:
            view = discord.ui.View()
            button = discord.ui.Button(label="Confirm", custom_id=CONFIRM_ID)

            async def confirm(inter: discord.Interaction) -> None:
                await inter.response.send_message("confirmed", ephemeral=True)

            button.callback = confirm
            view.add_item(button)
            await interaction.response.send_message("Choose:", view=view)

        @tree.command(name="form")
        async def form(interaction: discord.Interaction) -> None:
            class Form(discord.ui.Modal, title="Form"):
                answer = discord.ui.TextInput(label="Answer")

                async def on_submit(self, inter: discord.Interaction) -> None:
                    await inter.response.send_message(f"got {self.answer.value}")

            await interaction.response.send_modal(Form())

        @tree.command(name="v2panel")
        async def v2panel(interaction: discord.Interaction) -> None:
            layout = discord.ui.LayoutView()
            container = discord.ui.Container(
                discord.ui.TextDisplay("Card A"),
                discord.ui.TextDisplay("Card B"),
            )
            layout.add_item(container)
            await interaction.response.send_message(view=layout)

        return botforge_bot

    @pytest.mark.simcord(strict_sync=False)
    async def test_click_fires_callback_through_dispatch(self, simcord_env) -> None:  # type: ignore[no-untyped-def]
        guild = simcord_env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(simcord_env.create_user("alice"))

        await alice.slash(channel, "panel")
        message = channel.last_message
        buttons = [c for c in _iter_components(message) if isinstance(c, discord.components.Button)]
        assert any(b.custom_id == CONFIRM_ID for b in buttons)

        result = await alice.click(message, custom_id=CONFIRM_ID)
        assert result.response.content == "confirmed"
        assert result.ephemeral

    @pytest.mark.simcord(strict_sync=False)
    async def test_submission_fires_on_submit(self, simcord_env) -> None:  # type: ignore[no-untyped-def]
        guild = simcord_env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(simcord_env.create_user("alice"))

        shown = await alice.slash(channel, "form")
        assert shown.modal is not None
        field_id = shown.modal["components"][0]["components"][0]["custom_id"]
        submitted = await alice.submit_modal(shown, {field_id: "hello"})
        assert submitted.response.content == "got hello"

    @pytest.mark.simcord(strict_sync=False)
    async def test_layout_lands_with_v2_flag_and_tree(self, simcord_env) -> None:  # type: ignore[no-untyped-def]
        guild = simcord_env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(simcord_env.create_user("alice"))

        await alice.slash(channel, "v2panel")
        message = channel.last_message
        assert message.flags.value & IS_COMPONENTS_V2, "message must carry IS_COMPONENTS_V2"
        containers = [c for c in _iter_components(message) if isinstance(c, discord.components.Container)]
        assert len(containers) == 1
        texts = [c for c in containers[0].children if isinstance(c, discord.components.TextDisplay)]
        assert [t.content for t in texts] == ["Card A", "Card B"]


class TestSDKJourneys:
    """SDK archetype journeys: pagination edits in place, selects dispatch."""

    @pytest.fixture
    def simcord_bot(self, botforge_bot):  # type: ignore[no-untyped-def]
        from botforge.discord.ui import Ranking, render_ranking

        @botforge_bot.tree.command(name="leaderboard")
        async def leaderboard(interaction: discord.Interaction) -> None:
            ranking = Ranking("Classement", [(f"p{i}", str(100 - i)) for i in range(15)])
            screen = render_ranking(ranking, page_size=5)
            await interaction.response.send_message(view=screen.render())

        @botforge_bot.tree.command(name="pick")
        async def pick(interaction: discord.Interaction) -> None:
            from botforge.discord.ui import Container, Option, Row, SelectMenu, Text, UILayout

            async def on_choose(inter: discord.Interaction, values: list[str]) -> None:
                await inter.response.send_message(f"chose {values[0]}", ephemeral=True)

            menu = SelectMenu(
                custom_id="test:pick:main",
                options=(Option("A", "a"), Option("B", "b")),
                on_choose=on_choose,
            )
            view = UILayout().add(Container().add(Text("Pick one")).add(Row(menu))).build()
            await interaction.response.send_message(view=view)

        return botforge_bot

    @pytest.mark.simcord(strict_sync=False)
    async def test_leaderboard_pages_edit_in_place(self, simcord_env) -> None:  # type: ignore[no-untyped-def]
        guild = simcord_env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(simcord_env.create_user("alice"))
        await alice.slash(channel, "leaderboard")
        message = channel.last_message
        assert message.flags.value & IS_COMPONENTS_V2
        await alice.click(message, custom_id="ranking:page:next")
        await simcord_env._settle_internal()
        updated = channel.last_message
        assert updated.id == message.id, "pagination must edit in place, not repost"
        texts: list[str] = []

        def walk(component: object) -> None:
            children = getattr(component, "children", None) or ()
            for child in children:
                if isinstance(child, discord.components.TextDisplay):
                    texts.append(child.content)
                walk(child)

        for top in updated.components or []:
            if isinstance(top, discord.components.TextDisplay):
                texts.append(top.content)
            walk(top)
        joined = "\n".join(texts)
        assert "Page 2/3" in joined

    @pytest.mark.simcord(strict_sync=False)
    async def test_select_menu_dispatches_values(self, simcord_env) -> None:  # type: ignore[no-untyped-def]
        guild = simcord_env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(simcord_env.create_user("alice"))
        await alice.slash(channel, "pick")
        message = channel.last_message
        result = await alice.select(message, ["b"], custom_id="test:pick:main")
        assert result.ephemeral
        assert result.response.content == "chose b"
