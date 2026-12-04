"""The wizard engine — one question at a time, restart-proof (#433).

The core owns the wizard **machinery** — the accumulated state, the
ephemeral step plumbing, the select/confirm builders and the integer
validation — while each mod provides its own **steps** through the
registered step handlers. The mod keeps full control of what is asked
and what the answers do; the engine only makes the flow consistent
across every mod.

The state survives a reboot (#433, the #122 reconstruction contract
applied to flows): every step's interactive component carries a
**session id in its custom_id** (``<mod>:wizard:<session>:<step>:pick``
/ ``:ok``, dynamic items re-registered at every ``setup_hook``), the
run's partial state persists server-side (the state service, TTL
aligned on the wizard timeout) and ``from_custom_id`` rebuilds the
step from the stored state — a restart mid-wizard resumes instead of
dying. A session whose state is gone (expired, restarted store)
answers "the session expired, restart the flow" — never silence.
"""

from __future__ import annotations

import logging
import re
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import discord

logger = logging.getLogger("botforge.discord.ui.wizard")

WIZARD_TIMEOUT = 600
"""The wizard session's lifetime — the Redis TTL and the component
custom ids both align on it."""

CUSTOM_ID_BUDGET = 100
"""Discord caps a custom_id at 100 characters — ids, not text."""

_EXPIRED_KEY = "ui.wizard.expired"
_EXPIRED_FALLBACK = "This session expired — restart the flow."

StepHandler = Callable[..., Awaitable[None]]
"""A wizard step's continuation: ``(interaction, state)`` for a confirm
step, ``(interaction, state, value, label)`` for a select step."""


def _custom_id(mod: str, session: str, step: str, kind: str) -> str:
    """Build one wizard custom_id — fail fast over Discord's budget."""
    custom_id = f"{mod}:wizard:{session}:{step}:{kind}"
    if len(custom_id) > CUSTOM_ID_BUDGET:
        raise ValueError(
            f"wizard custom_id exceeds the {CUSTOM_ID_BUDGET}-char budget: {custom_id!r}"
        )
    return custom_id


def _catalog(bot: Any) -> Any:
    """Resolve the shared i18n catalog (the SDK's one allowed read)."""
    catalog = getattr(bot, "messages", None)
    if catalog is not None:
        return catalog
    from botforge.core.services.i18n import MessageCatalog

    config = getattr(bot, "config", None)
    return MessageCatalog(str(getattr(config, "config_dir", "config")) or "config")


def _tr(catalog: Any, key: str, locale: str, fallback: str = "") -> str:
    """Render one catalog key; the fallback when unknown."""
    if catalog is None:
        return fallback or key
    rendered = str(catalog.render(key, locale))
    return rendered if rendered != key else (fallback or key)


def _locale(interaction: discord.Interaction) -> str:
    """Return the clicker's client language (the ephemeral-surface rule)."""
    from botforge.discord.locales import interaction_locale

    return interaction_locale(interaction)


@dataclass
class WizardState:
    """The accumulated answers of one wizard run.

    ``session`` is the run's id — it rides every custom_id and keys
    the persisted entry; ``subject_id`` is the mod-defined object the
    run creates for (a season id, a ladder id, ...); ``answers``
    carries the raw values, ``labels`` their human-readable form for
    the recap.
    """

    subject_id: str
    session: str = field(default_factory=lambda: secrets.token_hex(4))
    name: str = ""
    answers: dict[str, Any] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)

    def set(self, key: str, value: Any, label: str | None = None) -> None:
        """Record one answer (and its recap label)."""
        self.answers[key] = value
        if label is not None:
            self.labels[key] = label

    def get(self, key: str, default: Any = None) -> Any:
        """Return one recorded answer (or the default)."""
        return self.answers.get(key, default)

    def payload(self) -> dict[str, Any]:
        """Return the JSON-serializable form (the persisted entry's value)."""
        return {
            "subject_id": self.subject_id,
            "session": self.session,
            "name": self.name,
            "answers": dict(self.answers),
            "labels": dict(self.labels),
        }

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> WizardState:
        """Rebuild the state from its stored form."""
        state = cls(
            subject_id=str(payload.get("subject_id", "")),
            session=str(payload.get("session", "") or secrets.token_hex(4)),
            name=str(payload.get("name", "")),
        )
        state.answers = dict(payload.get("answers") or {})
        state.labels = dict(payload.get("labels") or {})
        return state


# ---------------------------------------------------------------------------
# The persisted session store (the state service, TTL = wizard timeout)
# ---------------------------------------------------------------------------


def _state_service(interaction: discord.Interaction) -> Any:
    """Return the bot's state service; None when unwired.

    The flow still runs, it just does not survive a restart.
    """
    return getattr(interaction.client, "state_service", None)


async def _save_state(interaction: discord.Interaction, mod: str, state: WizardState) -> None:
    """Persist the run's state — the TTL rides the wizard timeout.

    Best-effort: a store failure logs, the flow continues.
    """
    service = _state_service(interaction)
    if service is None:
        logger.warning(
            "WIZARD: no state service — the session %s does not survive a restart", state.session
        )
        return
    try:
        await service.set_state(f"wizard/{mod}", state.session, state.payload(), ttl=WIZARD_TIMEOUT)
    except Exception:
        logger.warning("WIZARD: the state save failed (session %s)", state.session, exc_info=True)


async def _load_state(interaction: discord.Interaction, mod: str, session: str) -> WizardState | None:
    """Rebuild the run's state; None when gone (expired or restarted)."""
    service = _state_service(interaction)
    if service is None:
        return None
    try:
        payload = await service.get_state(f"wizard/{mod}", session)
    except Exception:
        logger.warning("WIZARD: the state read failed (session %s)", session, exc_info=True)
        return None
    return WizardState.from_payload(payload) if payload else None


async def _answer_expired(interaction: discord.Interaction) -> None:
    """Answer the graceful degradation note — the expiry, never silence."""
    message = _tr(_catalog(interaction.client), _EXPIRED_KEY, _locale(interaction), _EXPIRED_FALLBACK)
    try:
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)
    except Exception:
        logger.info("WIZARD: the expiry answer failed (benign)", exc_info=True)


# ---------------------------------------------------------------------------
# The step handlers registry (the closures' replacement)
# ---------------------------------------------------------------------------

_STEP_HANDLERS: dict[tuple[str, str], StepHandler] = {}


def register_wizard_step(mod: str, step: str, handler: StepHandler) -> None:
    """Declare one step's continuation — the boot-time wiring.

    The handler owns the chaining (it records the answer in the state
    and calls the next ``ask_*``); the engine owns the plumbing.
    """
    _STEP_HANDLERS[(mod, step)] = handler


def step_handler(mod: str, step: str) -> StepHandler:
    """Return the registered handler; the expiry answer's stand-in."""
    handler = _STEP_HANDLERS.get((mod, step))
    if handler is None:

        async def _unknown(interaction: discord.Interaction, *_args: Any) -> None:
            logger.error("WIZARD: no handler registered for %s/%s", mod, step)
            await _answer_expired(interaction)

        return _unknown
    return handler


# ---------------------------------------------------------------------------
# The restart-proof step components (dynamic items, #122)
# ---------------------------------------------------------------------------


class WizardPickSelect(
    discord.ui.DynamicItem[discord.ui.Select[Any]],
    template=r"(?P<mod>[a-z0-9_-]+):wizard:(?P<session>[a-z0-9]+):(?P<step>[a-z0-9_-]+):pick",
):
    """One wizard question's select — the session and step ride the custom_id."""

    def __init__(
        self,
        mod: str,
        session: str,
        step: str,
        placeholder: str = "",
        options: list[discord.SelectOption] | None = None,
    ) -> None:
        super().__init__(
            discord.ui.Select(
                placeholder=placeholder,
                options=options or [],
                custom_id=_custom_id(mod, session, step, "pick"),
            )
        )
        self.mod = mod
        self.session = session
        self.step = step

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item[Any],
        match: re.Match[str],
        /,
    ) -> WizardPickSelect:
        """Rebuild the step from the wire — the post-restart path."""
        return cls(match["mod"], match["session"], match["step"])

    async def callback(self, interaction: discord.Interaction) -> None:
        """Resume the flow: reload the state, hand the answer over."""
        state = await _load_state(interaction, self.mod, self.session)
        if state is None:
            await _answer_expired(interaction)
            return
        chosen = (getattr(self.item, "values", None) or [""])[0]
        label = next(
            (o.label for o in (getattr(self.item, "options", None) or []) if o.value == chosen),
            chosen,
        )
        await step_handler(self.mod, self.step)(interaction, state, chosen, label)


class WizardConfirmButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"(?P<mod>[a-z0-9_-]+):wizard:(?P<session>[a-z0-9]+):(?P<step>[a-z0-9_-]+):ok",
):
    """One wizard recap's confirm button — session and step in the custom_id."""

    def __init__(
        self,
        mod: str,
        session: str,
        step: str,
        label: str = "OK",
        style: discord.ButtonStyle = discord.ButtonStyle.success,
    ) -> None:
        super().__init__(
            discord.ui.Button(
                label=label,
                style=style,
                custom_id=_custom_id(mod, session, step, "ok"),
            )
        )
        self.mod = mod
        self.session = session
        self.step = step

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item[Any],
        match: re.Match[str],
        /,
    ) -> WizardConfirmButton:
        """Rebuild the step from the wire — the post-restart path."""
        return cls(match["mod"], match["session"], match["step"])

    async def callback(self, interaction: discord.Interaction) -> None:
        """Resume the flow: reload the state, run the confirm's step."""
        state = await _load_state(interaction, self.mod, self.session)
        if state is None:
            await _answer_expired(interaction)
            return
        await step_handler(self.mod, self.step)(interaction, state)


def register_wizard_items(bot: discord.Client) -> None:
    """Re-register the wizard components at every startup (setup_hook)."""
    bot.add_dynamic_items(WizardPickSelect)
    bot.add_dynamic_items(WizardConfirmButton)


# ---------------------------------------------------------------------------
# The mod-facing builders
# ---------------------------------------------------------------------------


async def send_step(interaction: discord.Interaction, content: str, view: discord.ui.View) -> None:
    """Send one step's ephemeral view, whatever the interaction state.

    A step can open from a fresh interaction (a button click in an
    admin panel) or from a callback on an already-answered one — the
    response/followup split is the engine's job, not the mod's.
    """
    if interaction.response.is_done():
        await interaction.followup.send(content=content, view=view, ephemeral=True)
    else:
        await interaction.response.send_message(content=content, view=view, ephemeral=True)


async def ask_select(
    interaction: discord.Interaction,
    *,
    mod: str,
    step: str,
    state: WizardState,
    placeholder: str,
    options: list[discord.SelectOption],
    content: str,
    empty_label: str | None = None,
) -> None:
    """Ask one question through a select menu (max 25 Discord options).

    The state persists server-side before the question lands; the
    registered ``step`` handler runs at click time with the chosen
    value and label — a reboot between the two resumes the flow. An
    empty option list falls back to a single ``empty_label`` entry so
    the flow can continue (the mod decides what "none" means).
    """
    if not options and empty_label is not None:
        options = [discord.SelectOption(label=empty_label, value="none")]
    await _save_state(interaction, mod, state)
    select = WizardPickSelect(mod, state.session, step, placeholder=placeholder, options=options[:25])
    view = discord.ui.View(timeout=None)
    view.add_item(select)
    await send_step(interaction, content, view)


async def ask_confirm(
    interaction: discord.Interaction,
    *,
    mod: str,
    step: str,
    state: WizardState,
    content: str,
    button_label: str,
    style: discord.ButtonStyle = discord.ButtonStyle.success,
) -> None:
    """Show a recap and one confirm button; the step handler finalizes.

    The recap content is mod-built (it knows its own steps' labels);
    the engine only owns the button plumbing — and the session's
    persistence, so the confirm survives a restart.
    """
    await _save_state(interaction, mod, state)
    button = WizardConfirmButton(mod, state.session, step, label=button_label, style=style)
    view = discord.ui.View(timeout=None)
    view.add_item(button)
    await send_step(interaction, content, view)


def parse_int(raw: str) -> int | None:
    """Parse one wizard text input into an int; None when invalid."""
    try:
        return int(raw.strip())
    except (ValueError, AttributeError):
        return None


__all__ = [
    "CUSTOM_ID_BUDGET",
    "WIZARD_TIMEOUT",
    "WizardConfirmButton",
    "WizardPickSelect",
    "WizardState",
    "ask_confirm",
    "ask_select",
    "parse_int",
    "register_wizard_items",
    "register_wizard_step",
    "send_step",
    "step_handler",
]
