"""The wizard engine's restart contract (#433): resume, never die.

The state rides the session id in the custom_id and the persisted
entry; ``from_custom_id`` rebuilds the step from the stored state — a
mid-wizard restart resumes, an expired session answers, never
silence. The fakes are duck-typed (ADR-0011): no real Discord
objects, only the surface the engine touches.
"""

from __future__ import annotations

from typing import Any

import pytest

from botforge.discord.ui.wizard import (
    CUSTOM_ID_BUDGET,
    WizardConfirmButton,
    WizardPickSelect,
    WizardState,
    _custom_id,
    ask_confirm,
    ask_select,
    register_wizard_step,
    step_handler,
)


class _FakeStore:
    """The state service's narrow seam — an in-memory dict with TTLs."""

    def __init__(self) -> None:
        self.entries: dict[str, dict[str, Any]] = {}
        self.tt_ls: dict[str, int] = {}

    async def get_state(self, scope: str, key: str) -> dict[str, Any] | None:
        return self.entries.get(f"{scope}:{key}")

    async def set_state(self, scope: str, key: str, value: dict[str, Any], ttl: int | None = None) -> bool:
        self.entries[f"{scope}:{key}"] = value
        if ttl is not None:
            self.tt_ls[f"{scope}:{key}"] = ttl
        return True


class _FakeResponse:
    def __init__(self) -> None:
        self.done = False
        self.sent: list[dict[str, Any]] = []

    def is_done(self) -> bool:
        return self.done

    async def send_message(self, *args: Any, **kwargs: Any) -> None:
        self.done = True
        self.sent.append({"args": args, "kwargs": kwargs})


class _FakeFollowup:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send(self, *args: Any, **kwargs: Any) -> None:
        self.sent.append({"args": args, "kwargs": kwargs})


class _FakeInteraction:
    def __init__(self, store: _FakeStore) -> None:
        self.client = _Client(store)
        self.response = _FakeResponse()
        self.followup = _FakeFollowup()
        self.locale = "en"
        self.guild_id = 42


class _Client:
    def __init__(self, store: _FakeStore) -> None:
        self.state_service = store
        self.messages = None
        self.config = None


async def _pick_handler(interaction: Any, state: WizardState, value: str, label: str) -> None:
    state.set("picked", value, label)
    await ask_confirm(
        interaction, mod="test", step="final", state=state, content="recap", button_label="OK"
    )


async def _confirm_handler(interaction: Any, state: WizardState) -> None:
    state.set("done", True)
    await interaction.response.send_message("finalized", ephemeral=True)


@pytest.fixture(autouse=True)
def _wire() -> None:
    register_wizard_step("test", "pick", _pick_handler)
    register_wizard_step("test", "final", _confirm_handler)


def test_the_custom_id_carries_the_session_and_stays_in_budget() -> None:
    custom_id = _custom_id("test", "a1b2c3d4", "pick", "pick")
    assert custom_id == "test:wizard:a1b2c3d4:pick:pick"
    assert len(custom_id) <= CUSTOM_ID_BUDGET


def test_the_custom_id_builder_fails_fast_over_the_budget() -> None:
    with pytest.raises(ValueError, match="budget"):
        _custom_id("a" * 60, "a1b2c3d4", "step" * 20, "pick")


@pytest.mark.asyncio
async def test_a_mid_wizard_restart_resumes_from_the_persisted_state() -> None:
    """The RESTART: the state was saved, the process died, a fresh
    WizardPickSelect rebuilds from the custom_id and the handler
    chains — the flow continues instead of dying."""
    store = _FakeStore()
    interaction = _FakeInteraction(store)
    state = WizardState(subject_id="season:42", session="a1b2c3d4")
    state.set("who", "merlin", "Merlin")
    await ask_select(
        interaction,
        mod="test",
        step="pick",
        state=state,
        placeholder="pick",
        options=[__import__("discord").SelectOption(label="One", value="1")],
        content="which?",
    )
    assert store.entries["wizard/test:a1b2c3d4"]["answers"]["who"] == "merlin"
    assert store.tt_ls["wizard/test:a1b2c3d4"] == 600

    # the restart: a rebuilt item (exactly what from_custom_id returns)
    import re

    pick_tpl = r"(?P<mod>[a-z0-9_-]+):wizard:(?P<session>[a-z0-9]+):(?P<step>[a-z0-9_-]+):pick"
    rebuilt = await WizardPickSelect.from_custom_id(
        None,  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        re.match(pick_tpl, "test:wizard:a1b2c3d4:pick:pick"),  # type: ignore[arg-type]
    )
    rebuilt.item._values = ["1"]  # the wire's refresh path, simulated
    rebuilt.item._options = [__import__("discord").SelectOption(label="One", value="1")]
    fresh = _FakeInteraction(store)
    await rebuilt.callback(fresh)
    # the pick handler chained: the confirm step's state is saved back
    assert store.entries["wizard/test:a1b2c3d4"]["answers"]["picked"] == "1"
    # and the confirm itself resumes to the final handler
    ok_tpl = r"(?P<mod>[a-z0-9_-]+):wizard:(?P<session>[a-z0-9]+):(?P<step>[a-z0-9_-]+):ok"
    confirm = await WizardConfirmButton.from_custom_id(
        None,  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        re.match(ok_tpl, "test:wizard:a1b2c3d4:final:ok"),  # type: ignore[arg-type]
    )
    fresh2 = _FakeInteraction(store)
    await confirm.callback(fresh2)
    assert any("finalized" in str(sent) for sent in fresh2.response.sent), "the flow finalized"


@pytest.mark.asyncio
async def test_an_expired_session_answers_never_silence() -> None:
    """The state is gone (expired TTL, restarted store): the click is
    ANSWERED with the expiry note, not a dead interaction."""
    store = _FakeStore()
    store.entries.clear()  # everything expired
    interaction = _FakeInteraction(store)
    state = WizardState(subject_id="season:42", session="0000dead")
    await ask_confirm(
        interaction, mod="test", step="final", state=state, content="recap", button_label="OK"
    )
    # the store went away after the render — the click finds nothing
    store.entries.clear()
    button = WizardConfirmButton("test", "0000dead", "final")
    fresh = _FakeInteraction(store)
    await button.callback(fresh)
    assert fresh.response.sent, "the expired session is answered, never silent"


@pytest.mark.asyncio
async def test_an_unregistered_step_answers_the_expiry() -> None:
    handler = step_handler("test", "nobody-registered-this")
    fresh = _FakeInteraction(_FakeStore())
    await handler(fresh)
    assert fresh.response.sent, "an unknown step degrades to the expiry answer"


def test_the_state_payload_round_trips() -> None:
    state = WizardState(subject_id="season:42", session="a1b2c3d4", name="Season 42")
    state.set("who", "merlin", "Merlin")
    reborn = WizardState.from_payload(state.payload())
    assert reborn.subject_id == "season:42"
    assert reborn.session == "a1b2c3d4"
    assert reborn.get("who") == "merlin"
    assert reborn.labels["who"] == "Merlin"
