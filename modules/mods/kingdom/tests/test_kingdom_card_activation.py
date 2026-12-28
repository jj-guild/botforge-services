"""Pasatho Patch v1 — reusable card activation confirmation pilot."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from botforge.mods.kingdom.attacks import AttackService
from botforge.mods.kingdom.cogs.kingdom import card_activation as cards
from botforge.mods.kingdom.cogs.kingdom import card_composite, lieux
from botforge.mods.kingdom.cogs.kingdom import regie
from botforge.mods.kingdom.cogs.kingdom.strings import strings as mod_strings
from botforge.mods.kingdom.economy import (
    ArmsMasteryRushActiveError,
    NoArmsMasteryTokenError,
)
from botforge.mods.kingdom.errors import USER_KEY_BY_CODE


def _interaction() -> Any:
    return SimpleNamespace(
        user=SimpleNamespace(id="u1"),
        guild_id="g1",
        locale="fr",
        client=SimpleNamespace(),
        response=SimpleNamespace(),
    )


def _texts(view: Any) -> str:
    return "\n".join(
        str(item.content)
        for item in view.walk_children()
        if hasattr(item, "content")
    )


def _ids(view: Any) -> set[str]:
    return {
        str(item.custom_id)
        for item in view.walk_children()
        if getattr(item, "custom_id", None)
    }


@pytest.mark.asyncio
async def test_confirmation_shows_stock_effect_question_and_persistent_buttons(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[dict[str, Any]] = []

    async def fake_open(interaction: Any, *args: Any, **kwargs: Any) -> None:
        opened.append(kwargs)

    monkeypatch.setattr(cards, "open_unique_ephemeral", fake_open)
    monkeypatch.setattr(cards, "strings_for", lambda _interaction: mod_strings("fr"))
    monkeypatch.setattr(cards, "_card_label", lambda _interaction, _card: ("⚔️", "Jeu d’armes"))
    monkeypatch.setattr(cards, "_card_media", lambda _interaction, _card: [])

    await cards.open_card_confirmation(
        _interaction(),
        card="jeu_d_armes",
        parent="remparts",
        stock=1,
        details=("Effet de démonstration", "IA actuelle : 1/5"),
        tags=("Défense", "IA"),
        composite=False,
    )

    view = opened[0]["view"]
    body = _texts(view)
    ids = _ids(view)
    assert "Jeu d’armes" in body
    assert "Effet de démonstration" in body
    assert "Carte en main" in body and "1" in body
    assert "Veux-tu jouer cette carte ?" in body
    assert "kingdoms:card:apply:remparts:jeu_d_armes" in ids
    assert "kingdoms:card:cancel:remparts:jeu_d_armes" in ids


@pytest.mark.asyncio
async def test_composite_uses_live_text_native_buttons_and_attachment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[dict[str, Any]] = []
    rendered: dict[str, Any] = {}
    attachment = object()

    async def fake_open(interaction: Any, *args: Any, **kwargs: Any) -> None:
        opened.append(kwargs)

    async def fake_composite(_card: str, **kwargs: Any) -> Any:
        rendered.update(kwargs)
        return attachment

    monkeypatch.setattr(cards, "open_unique_ephemeral", fake_open)
    monkeypatch.setattr(cards, "strings_for", lambda _interaction: mod_strings("fr"))
    monkeypatch.setattr(cards, "_card_label", lambda _interaction, _card: ("⚔️", "⚔️ Jeu d’armes"))
    monkeypatch.setattr(card_composite, "card_composite_file", fake_composite)

    await cards.open_card_confirmation(
        _interaction(),
        card="jeu_d_armes",
        parent="remparts",
        stock=2,
        details=("Effet court", "IA actuelle : 3/5"),
        muted_indexes=(1,),
    )

    assert rendered["title"] == "Jeu d’armes"
    assert rendered["stock"] == 2
    assert rendered["lines"] == ["Effet court", "IA actuelle : 3/5"]
    assert rendered["muted_indexes"] == [1]
    assert rendered["filename"] == "jeu_d_armes-activation.png"
    assert opened[0]["files"] == [attachment]
    body = _texts(opened[0]["view"])
    assert "Jeu d’armes" not in body
    assert "Effet court" not in body
    assert "Veux-tu jouer cette carte ?" not in body
    assert _ids(opened[0]["view"]) == {
        "kingdoms:card:apply:remparts:jeu_d_armes",
        "kingdoms:card:cancel:remparts:jeu_d_armes",
    }


@pytest.mark.asyncio
async def test_composite_failure_uses_stacked_fallback_without_applying(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fallback: dict[str, Any] = {}

    async def fake_composite(_card: str, **_kwargs: Any) -> Any:
        raise RuntimeError("renderer unavailable")

    async def fake_fallback(_interaction: Any, **kwargs: Any) -> None:
        fallback.update(kwargs)

    monkeypatch.setattr(cards, "strings_for", lambda _interaction: mod_strings("fr"))
    monkeypatch.setattr(cards, "_card_label", lambda _interaction, _card: ("⚔️", "Jeu d’armes"))
    monkeypatch.setattr(card_composite, "card_composite_file", fake_composite)
    monkeypatch.setattr(cards, "_open_stacked_confirmation", fake_fallback)

    await cards.open_card_confirmation(
        _interaction(),
        card="jeu_d_armes",
        parent="remparts",
        stock=1,
        details=("Effet court",),
    )

    assert fallback["card"] == "jeu_d_armes"
    assert fallback["stock"] == 1


@pytest.mark.asyncio
async def test_apply_uses_engine_once_and_builds_real_receipt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    interaction = _interaction()
    lord = SimpleNamespace(id="u1")
    kingdom = SimpleNamespace(id="k1")
    calls: list[tuple[str, str]] = []

    class Economy:
        async def use_jeu_d_armes(self, kingdom_id: str, lord_id: str) -> tuple[int, bool]:
            calls.append((kingdom_id, lord_id))
            return (1, True)

    stack = SimpleNamespace(economy=Economy())

    async def fake_resolve(_interaction: Any, _strings: dict[str, str]) -> Any:
        return lord, kingdom, stack

    states = iter(
        [
            {"purchases": {"jeu_d_armes_stock": 1, "jeu_d_armes": 0}, "ai": 1},
            {
                "purchases": {
                    "jeu_d_armes_stock": 0,
                    "jeu_d_armes": 1,
                    "jeu_d_armes_rush:u1": 1,
                },
                "ai": 2,
            },
        ]
    )
    result: dict[str, Any] = {}

    async def fake_result(_interaction: Any, **kwargs: Any) -> None:
        result.update(kwargs)

    async def fake_gather(_stack: Any, _kingdom: Any) -> dict[str, Any]:
        return next(states)

    monkeypatch.setattr(cards, "strings_for", lambda _interaction: mod_strings("fr"))
    monkeypatch.setattr(lieux, "_lord_kingdom_of", fake_resolve)
    monkeypatch.setattr(lieux, "_gather_state", fake_gather)
    monkeypatch.setattr(
        lieux,
        "_ai_display",
        lambda _strings, state, _kingdom: (state["ai"], "Test"),
    )
    monkeypatch.setattr(lieux, "lieux_strings", lambda _locale: {})
    monkeypatch.setattr(lieux, "_locale_of", lambda _interaction: "fr")
    monkeypatch.setattr(cards, "_open_activation_result", fake_result)

    await cards._apply_confirmed(interaction, "remparts", "jeu_d_armes")

    assert calls == [("k1", "u1")]
    assert result["parent"] == "remparts"
    assert result["card"] == "jeu_d_armes"
    assert result["ai_before"] == 1
    assert result["ai_after"] == 2
    assert result["stock_after"] == 0
    assert result["leveled"] is True
    assert result["rush_active"] is True


@pytest.mark.asyncio
async def test_cancel_returns_to_parent_without_an_engine_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[str] = []

    async def fake_open(_interaction: Any, kind: str) -> None:
        opened.append(kind)

    monkeypatch.setattr(lieux, "_open_lieu", fake_open)
    button = cards.CardActivationCancelButton("remparts", "jeu_d_armes", "Annuler")
    await button.callback(_interaction())
    assert opened == ["remparts"]


@pytest.mark.asyncio
async def test_disabled_switch_blocks_old_confirmation_without_consumption(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    notes: list[str] = []

    async def fake_enabled(_interaction: Any) -> bool:
        return False

    async def fake_open(_interaction: Any, content: str, **_kwargs: Any) -> None:
        notes.append(content)

    monkeypatch.setattr(cards, "card_activation_enabled", fake_enabled)
    monkeypatch.setattr(cards, "open_unique_ephemeral", fake_open)
    monkeypatch.setattr(cards, "strings_for", lambda _interaction: mod_strings("fr"))

    button = cards.CardActivationApplyButton("remparts", "jeu_d_armes", "Appliquer")
    await button.callback(_interaction())

    assert len(notes) == 1
    assert "désactivée" in notes[0]


@pytest.mark.asyncio
async def test_remparts_button_uses_confirmation_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    interaction = _interaction()
    lord = SimpleNamespace(id="u1")
    kingdom = SimpleNamespace(id="k1", traquenard_until=0)

    class Attacks:
        player_attack_delay_minutes = 360

        async def _lord_tracked_by_corbeau(self, _lord_id: str, _now: datetime) -> bool:
            return False

        def _jeu_d_armes_delay_after_rush(
            self, _season: Any, _now: datetime, normal_delay: int
        ) -> int:
            return normal_delay - 60

    class Kingdoms:
        async def current_season(self) -> Any:
            return SimpleNamespace()

    stack = SimpleNamespace(attacks=Attacks(), kingdoms=Kingdoms())
    captured: dict[str, Any] = {}

    async def fake_resolve(_interaction: Any, _strings: dict[str, str]) -> Any:
        return lord, kingdom, stack

    async def fake_enabled(_interaction: Any) -> bool:
        return True

    async def fake_confirmation(_interaction: Any, **kwargs: Any) -> None:
        captured.update(kwargs)

    async def fake_gather(_stack: Any, _kingdom: Any) -> dict[str, Any]:
        return {
            "base_ai": 1,
            "purchases": {"jeu_d_armes_stock": 1, "jeu_d_armes": 0},
        }

    monkeypatch.setattr(lieux, "_lord_kingdom_of", fake_resolve)
    monkeypatch.setattr(lieux, "_gather_state", fake_gather)
    monkeypatch.setattr(cards, "card_activation_enabled", fake_enabled)
    monkeypatch.setattr(cards, "open_card_confirmation", fake_confirmation)

    button = lieux.LieuxRempartsUseButton("jeu_d_armes")
    await button.callback(interaction)

    assert captured["card"] == "jeu_d_armes"
    assert captured["parent"] == "remparts"
    assert captured["stock"] == 1
    assert captured["details"][0] == mod_strings("fr")["card_activation_effect_short"]
    assert captured["details"][1] == mod_strings("fr")["card_activation_rush_short"].format("1\u00a0h")
    assert "Classique" not in captured["details"][1]
    assert "Bêta" not in captured["details"][1]
    assert "IA actuelle" in captured["details"][2]
    assert captured["muted_indexes"] == (2,)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("normal", "rushed", "tracked", "expected_key", "expected_label"),
    [
        (360, 300, False, "card_activation_rush_short", "1\u00a0h"),
        (10, 8, False, "card_activation_rush_short", "2\u00a0min"),
        (60, 18, False, "card_activation_rush_short", "42\u00a0min"),
        (5, 5, False, "card_activation_rush_floor_short", None),
        (360, 300, True, "card_activation_rush_corbeau_short", None),
    ],
)
async def test_rush_preview_uses_the_live_engine_result(
    normal: int,
    rushed: int,
    tracked: bool,
    expected_key: str,
    expected_label: str | None,
) -> None:
    class Attacks:
        player_attack_delay_minutes = normal

        async def _lord_tracked_by_corbeau(self, _lord_id: str, _now: datetime) -> bool:
            return tracked

        def _jeu_d_armes_delay_after_rush(
            self, _season: Any, _now: datetime, _normal_delay: int
        ) -> int:
            return rushed

    class Kingdoms:
        async def current_season(self) -> Any:
            return SimpleNamespace()

    stack = SimpleNamespace(attacks=Attacks(), kingdoms=Kingdoms())
    catalog = mod_strings("fr")

    text = await lieux._jeu_d_armes_rush_text(
        stack, SimpleNamespace(id="u1"), catalog
    )

    expected = str(catalog[expected_key])
    if expected_label is not None:
        expected = expected.format(expected_label)
    assert text == expected
    assert "Classique" not in text
    assert "Bêta" not in text


@pytest.mark.asyncio
async def test_remparts_button_falls_back_to_legacy_when_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    interaction = _interaction()
    lord = SimpleNamespace(id="u1")
    kingdom = SimpleNamespace(id="k1")
    stack = SimpleNamespace()
    legacy: list[str] = []

    async def fake_resolve(_interaction: Any, _strings: dict[str, str]) -> Any:
        return lord, kingdom, stack

    async def fake_enabled(_interaction: Any) -> bool:
        return False

    async def fake_legacy(
        _interaction: Any,
        _stack: Any,
        _strings: dict[str, str],
        card: str,
        _kingdom: Any,
    ) -> None:
        legacy.append(card)

    import botforge.mods.kingdom.cogs.market as market

    monkeypatch.setattr(lieux, "_lord_kingdom_of", fake_resolve)
    monkeypatch.setattr(cards, "card_activation_enabled", fake_enabled)
    monkeypatch.setattr(market, "_use_wizard", fake_legacy)

    button = lieux.LieuxRempartsUseButton("jeu_d_armes")
    await button.callback(interaction)

    assert legacy == ["jeu_d_armes"]


@pytest.mark.asyncio
async def test_regie_switch_defaults_on_and_can_rollback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Cache:
        def __init__(self) -> None:
            self.data: dict[str, Any] = {}

        async def get(self, key: str) -> Any:
            return self.data.get(key)

        async def set(self, key: str, value: Any) -> None:
            self.data[key] = value

    cache = Cache()
    monkeypatch.setattr(regie, "_cache", lambda _bot: cache)

    assert await regie.regie_open(SimpleNamespace(), "g1", "card_activation_confirmation")
    await regie.set_switch(SimpleNamespace(), "g1", "card_activation_confirmation", False)
    assert not await regie.regie_open(SimpleNamespace(), "g1", "card_activation_confirmation")


@pytest.mark.parametrize(
    ("normal", "beta", "cutoff", "draft", "expected"),
    [
        (360, False, 15, 5, 300),
        (60, False, 15, 5, 18),
        (10, True, 5, 3, 8),
        (5, True, 5, 3, 5),
        (60, True, 5, 3, 58),
    ],
)
def test_delay_rule_preserves_format_and_phase_floor(
    monkeypatch: pytest.MonkeyPatch,
    normal: int,
    beta: bool,
    cutoff: int,
    draft: int,
    expected: int,
) -> None:
    import botforge.mods.kingdom.beta_weekend as beta_weekend

    monkeypatch.setattr(beta_weekend, "beta_started", lambda _season, _timestamp: beta)
    service = SimpleNamespace(
        _config=SimpleNamespace(
            attacks=SimpleNamespace(
                jeu_d_armes_rush_classic_minutes=60,
                jeu_d_armes_rush_beta_minutes=2,
                jeu_d_armes_phase_reaction_minutes=3,
                defense_cutoff_minutes=cutoff,
                pick_ban_lead_minutes=draft,
            )
        )
    )

    delay = AttackService._jeu_d_armes_delay_after_rush(
        service,
        object(),
        datetime.now(UTC),
        normal,
    )
    assert delay == expected


def test_economy_errors_have_localizable_user_keys() -> None:
    no_stock = NoArmsMasteryTokenError("stock zero")
    rush_active = ArmsMasteryRushActiveError("rush active")

    assert no_stock.user_key == "errors.no_arms_mastery_token"
    assert rush_active.user_key == "errors.arms_mastery_rush_active"
    assert USER_KEY_BY_CODE[no_stock.code] == no_stock.user_key
    assert USER_KEY_BY_CODE[rush_active.code] == rush_active.user_key


def test_error_text_uses_the_core_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    interaction = _interaction()
    rendered: list[tuple[str, str]] = []

    class Catalog:
        def render(self, key: str, locale: str) -> str:
            rendered.append((key, locale))
            return "Plus de Jeu d’armes en réserve."

    interaction.client.messages = Catalog()
    monkeypatch.setattr(cards, "strings_for", lambda _interaction: mod_strings("fr"))

    text = cards._error_text(interaction, NoArmsMasteryTokenError("raw English"))

    assert text == "Plus de Jeu d’armes en réserve."
    assert rendered == [("errors.no_arms_mastery_token", "fr")]
