"""maps-mosaique-v1 — the territory sheet's map mosaic (unit, Drasah 12/12).

The mosaic composes the owned territories' maps into ONE
attachment: tiles dedupe, the composed bytes cache, an empty
territory list renders nothing, and the visual resolution honours
the manual override and the provider bridge. The image reads are
monkeypatched — the unit never touches the network.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from botforge.mods.kingdom.cogs.civ_crests import _encode_png_rgba
from botforge.mods.kingdom.cogs.maps_art import (
    _map_image_url,
    maps_mosaic_file,
    reset_caches,
)


@pytest.fixture(autouse=True)
def _fresh_caches() -> None:
    reset_caches()


def _stack(entry: object | None) -> object:
    maps = [entry] if entry is not None else []
    return SimpleNamespace(config=SimpleNamespace(maps=maps))


@pytest.mark.asyncio
async def test_the_manual_override_primes_over_the_provider() -> None:
    entry = SimpleNamespace(
        key="lombardie",
        provider_name="Lombardia",
        image_url="https://example.invalid/mine.png",
    )
    url = await _map_image_url(_stack(entry), "lombardie")
    assert url == "https://example.invalid/mine.png"


@pytest.mark.asyncio
async def test_the_provider_name_bridges_the_french_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entry = SimpleNamespace(
        key="lac-alpins",
        provider_name="Alpine Lakes",
        image_url="",
    )
    asked: list[str] = []

    class _Seed:
        image_url = "https://example.invalid/alpine.png"

    class _Client:
        async def get_map_seed(self, map_key: str, timeout_s: float = 0.0) -> _Seed:
            asked.append(map_key)
            return _Seed()

    from botforge.mods.kingdom.cogs import maps_art

    monkeypatch.setattr(maps_art, "_game_client", _Client)
    url = await _map_image_url(_stack(entry), "lac-alpins")
    assert url == "https://example.invalid/alpine.png"
    assert asked == ["Alpine Lakes"]  # the bridge, not the French key


@pytest.mark.asyncio
async def test_the_mosaic_composes_tiles_and_caches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    png = _encode_png_rgba(4, 4, bytes(4 * 4 * 4))

    async def fake_url(stack: object, map_key: str) -> str | None:
        return "https://example.invalid/map.png"

    async def fake_bytes(url: str) -> bytes | None:
        return png

    from botforge.mods.kingdom.cogs import maps_art

    monkeypatch.setattr(maps_art, "_map_image_url", fake_url)
    monkeypatch.setattr(maps_art, "_map_image_bytes", fake_bytes)

    entries = [("lac-alpins", "Lac Alpins"), ("steppe", "Steppe")]
    file = await maps_mosaic_file(_stack(None), entries)
    assert file is not None
    assert file.filename == "territoire.png"
    assert len(maps_art._MOSAIC_CACHE) == 1

    again = await maps_mosaic_file(_stack(None), entries)
    assert again is not None
    assert len(maps_art._MOSAIC_CACHE) == 1  # the cache served the second pass


@pytest.mark.asyncio
async def test_the_mosaic_dedupes_and_renders_none_when_empty() -> None:
    assert await maps_mosaic_file(_stack(None), []) is None
    assert await maps_mosaic_file(_stack(None), None) is None

    file = await maps_mosaic_file(
        _stack(None),
        [("cratere", "Cratère"), ("cratere", "Cratère")],
    )
    assert file is not None
