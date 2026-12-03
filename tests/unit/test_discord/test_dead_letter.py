"""The dead-letter catch-all (#433): the unknown custom_id is answered
and logged, never a silent death."""

from __future__ import annotations

from typing import Any

import discord
import pytest

from botforge.discord.dead_letter import GRACE_S, schedule_dead_letter_check


class _FakeResponse:
    def __init__(self) -> None:
        self.done = False
        self.sent: list[dict[str, Any]] = []

    def is_done(self) -> bool:
        return self.done

    async def send_message(self, *args: Any, **kwargs: Any) -> None:
        self.done = True
        self.sent.append({"args": args, "kwargs": kwargs})


class _FakeInteraction:
    type = discord.InteractionType.component
    guild_id = 42
    locale = "en"

    def __init__(self, custom_id: str) -> None:
        self.data = {"custom_id": custom_id}
        self.response = _FakeResponse()
        self.user = None
        self.client = None


@pytest.mark.asyncio
async def test_the_unknown_custom_id_is_answered_after_the_grace_window(caplog) -> None:
    interaction = _FakeInteraction("nobody:knows:this")
    schedule_dead_letter_check(None, interaction)  # type: ignore[arg-type]
    assert not interaction.response.sent, "the real handlers keep the first 2 seconds"
    import asyncio

    await asyncio.sleep(GRACE_S + 0.1)
    assert interaction.response.sent, "the orphan click is answered, never silent"
    assert "expired" in str(interaction.response.sent[0])


@pytest.mark.asyncio
async def test_an_answered_interaction_is_never_touched() -> None:
    interaction = _FakeInteraction("known:item")
    schedule_dead_letter_check(None, interaction)  # type: ignore[arg-type]
    interaction.response.done = True
    import asyncio

    await asyncio.sleep(GRACE_S + 0.1)
    assert not interaction.response.sent, "a handled interaction stays answered by its handler"
