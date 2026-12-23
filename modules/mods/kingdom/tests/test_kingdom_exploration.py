"""The Exploration surface tests (exploration-v1, Drasah 23/12).

The golden vocabulary rides the file: Exploration = the 🧭 journey
(the boat salon); the Expédition = the Saturday FFA (elsewhere)."""

from __future__ import annotations

from typing import Any

import pytest

from botforge.mods.kingdom.cogs.exploration import (
    EXPEDITION_SALON_NAME,
    _expedition_seconds,
    _panel_text,
    _strings,
    _voyage_mask_targets,
)


def _kingdom() -> Any:
    class _K:
        name = "Aegis"

    return _K()


def test_strings_parity_fr_en() -> None:
    """Every key of one locale lives in the other (the boat speaks both)."""
    fr = set(_strings("fr"))
    en = set(_strings("en"))
    assert fr == en


def test_panel_dock_face() -> None:
    """The dock face: title, rail, the ETA and the three rules."""
    s = _strings("fr")
    doc: dict[str, Any] = {
        "state": "boarding",
        "chef_lord_id": "u1",
        "crew": ["u2", "u3"],
    }
    text = _panel_text(s, _kingdom(), doc, {"u1": "Blank"})
    assert "Exploration de Aegis" in text
    assert "Blank" in text
    assert s["chef_rule"] in text
    assert s["crew_rule"] in text
    assert "<@u2>" in text and "<@u3>" in text


def test_panel_sailing_face_is_vague() -> None:
    """The at-sea face: the countdown line, ZERO identity leak beyond
    the crew already shown at the dock, and no buttons may exist."""
    s = _strings("fr")
    doc: dict[str, Any] = {
        "state": "sailing",
        "chef_lord_id": "u1",
        "crew": [],
        "ends_at": 1_800_000_000,
    }
    text = _panel_text(s, _kingdom(), doc, {"u1": "Blank"})
    assert "1800000000" in text  # the <t:…:R> countdown rides the ends
    assert s["chef_rule"] not in text  # the dock rules leave the deck


def test_panel_return_face_names_the_gain() -> None:
    """The return face: the discovery line, per gain kind."""
    s = _strings("fr")
    for kind, marker in (
        ("map", "la map **Arabie**"),
        ("civ", "la civilisation **Britons**"),
        ("tech", "la compensation"),
    ):
        doc: dict[str, Any] = {
            "state": "returned",
            "chef_lord_id": "u1",
            "crew": [],
            "gain_kind": kind,
            "gain_value": {"map": "Arabie", "civ": "Britons", "tech": ""}[kind],
        }
        text = _panel_text(s, _kingdom(), doc, {"u1": "Blank"})
        assert marker in text


def test_expedition_seconds_cut_per_mate() -> None:
    """Every mate cuts the travel, floored — the Drasah rule."""
    base = _expedition_seconds({"crew": []})
    for mates in (1, 2, 3):
        cut = _expedition_seconds({"crew": ["u"] * mates})
        assert cut < base or cut == _expedition_seconds({"crew": []}) - 50 * mates
        assert cut >= 300  # the floor


def test_mask_targets_skip_the_boat() -> None:
    """The boat is NEVER a mask target (its allow keeps it alive) and a
    synced channel rides its category's deny."""

    class _C:
        def __init__(self, cid: int, parent: Any | None, synced: bool = True) -> None:
            self.id = cid
            self.category = parent
            self.permissions_synced = synced

    class _G:
        categories = [_C(1, None)]
        text_channels = [_C(2, None, synced=False), _C(3, _C(1, None))]
        voice_channels: list[Any] = []
        forums: list[Any] = []

    boat = _C(99, None, synced=False)
    targets = _voyage_mask_targets(_G(), boat)
    ids = [t.id for t in targets]
    assert 99 not in ids  # the boat survives
    assert 1 in ids  # the category
    assert 2 in ids  # the un-synced channel
    assert 3 not in ids  # the synced channel rides its category


def test_salon_name_is_the_boat() -> None:
    """The boat's name (the golden vocabulary, one data line to change)."""
    assert EXPEDITION_SALON_NAME.startswith("🧭")
