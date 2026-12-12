"""Kingdom mod — territory map mosaics (maps-mosaique-v1, Drasah 12/12).

The territory sheet reads as a bare text list — the game designer
wants the REAL map visuals riding with the names (the #369 backlog
note: the platform's map thumbnails ALREADY live in the aoe2 game
service, seeded by the maps import tool — they are CONSUMED here,
never re-created). The seam is the game service's gRPC client
("GameDataClient.get_map_seed"), never its database.

The catalog's key is FRENCH (lac-alpin) while the provider
(Liquipedia) knows the map by its ENGLISH name — the MapEntry
carries the bridge ("provider_name"), and the game
designer's MANUAL visual ("image_url") primes over the
provider's. The provider rides a pacing and a circuit breaker
(a burst of lookups fails FAST — the live lesson: a first
5-map pass resolved ONE and dropped the rest), so a FAILED
resolution is NEVER cached: the next pass retries it, and the
sheet fills itself progressively. The composition rides the SAME
pure-Python mosaic engine the civ crests use: one tile per map,
the display name captioned above, five tiles per row, bytes
cached per map and per composed set. A missing image or a failed
decode is cosmetic-only — the caption stays, the sheet never
breaks.
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
from typing import Any

import discord
import httpx

from .civ_crests import (
    MOSAIC_CAPTION_H,
    MOSAIC_CAPTION_Y,
    MOSAIC_COLS,
    MOSAIC_CREST,
    MOSAIC_TILE,
    _decode_png_rgba,
    _draw_caption,
    _encode_png_rgba,
    _mosaic_fingerprint,
    _paste,
    _resample_rgba,
)

logger = logging.getLogger("kingdom.maps_art")

_MOSAIC_CACHE: dict[str, bytes] = {}
_MOSAIC_CACHE_MAX = 8
_URL_CACHE: dict[str, str] = {}
_URL_CACHE_MAX = 512
_BYTES_CACHE: dict[str, bytes] = {}
_BYTES_CACHE_MAX = 32
_GAME_TIMEOUT = 120.0
_MISS_BREATH_S = 1.0


def _catalog_entry(stack: Any, map_key: str) -> Any:
    """The map's catalog entry (None when the catalog has no such key)."""
    try:
        for entry in getattr(getattr(stack, "config", None), "maps", ()) or ():
            if str(getattr(entry, "key", "")) == str(map_key):
                return entry
    except Exception:  # noqa: BLE001 — a broken catalog is cosmetic
        logger.warning("MAPS ART: catalog read failed", exc_info=True)
    return None


def _game_client() -> Any:
    """The aoe2 game service client (None when the env is unwired)."""
    uri = os.environ.get("GAME_AOE2_URI", "")
    if not uri:
        return None
    from botforge.game_aoe2.client import GameDataClient

    return GameDataClient(uri)


async def _map_image_url(stack: Any, map_key: str) -> str | None:
    """The map's visual URL, manual override first.

    The designer's manual "image_url" primes; otherwise the
    provider's thumbnail is resolved through the game service's
    gRPC seam — the catalog entry's "provider_name" bridges the
    French key to the provider's English map name. Only SUCCESS
    is cached: a miss (page unknown, circuit open, provider
    unwired) stays uncached so the next pass retries it, and the
    lookup breathes a second after a miss so a burst does not
    re-trip the provider's breaker.
    """
    key = str(map_key or "").strip()
    if not key:
        return None
    cached = _URL_CACHE.get(key)
    if cached is not None:
        return cached
    url: str | None = None
    entry = _catalog_entry(stack, key) if stack is not None else None
    override = str(getattr(entry, "image_url", "") or "").strip()
    if override:
        url = override
    else:
        provider_key = str(getattr(entry, "provider_name", "") or "").strip() or key
        client = _game_client()
        if client is not None:
            try:
                seed = await client.get_map_seed(provider_key, timeout_s=_GAME_TIMEOUT)
                url = str(getattr(seed, "image_url", "") or "") or None
            except Exception:  # noqa: BLE001 — cosmetic, never a blocker
                logger.warning("MAPS ART: map seed read failed (%s)", provider_key, exc_info=True)
        if url is None:
            # the provider breathes and the NEXT pass retries
            await asyncio.sleep(_MISS_BREATH_S)
            return None
    if len(_URL_CACHE) >= _URL_CACHE_MAX:
        _URL_CACHE.pop(next(iter(_URL_CACHE)))
    _URL_CACHE[key] = str(url)
    return str(url)


async def _map_image_bytes(url: str) -> bytes | None:
    """Download one map image (best effort, success-only cache).

    A failed download is NEVER cached — the next pass retries it.
    """
    cached = _BYTES_CACHE.get(url)
    if cached is not None:
        return cached
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            response = await client.get(url)
            response.raise_for_status()
            data = response.content
    except Exception:  # noqa: BLE001 — cosmetic, never a blocker
        logger.warning("MAPS ART: map image download failed", exc_info=True)
        await asyncio.sleep(_MISS_BREATH_S)
        return None
    if len(_BYTES_CACHE) >= _BYTES_CACHE_MAX:
        _BYTES_CACHE.pop(next(iter(_BYTES_CACHE)))
    _BYTES_CACHE[url] = data
    return data


async def maps_mosaic_file(
    stack: Any, entries: Any, filename: str = "territoire.png"
) -> discord.File | None:
    """Compose the territories' maps into ONE mosaic attachment.

    "entries" pairs each territory's map key with its display
    name (the caption strip). None = no territory to render. The
    encoded PNG is cached per composed set — an unchanged territory
    list reuses the previous bytes and costs zero reads.
    """
    tiles: list[tuple[str, str]] = []
    seen: set[str] = set()
    for entry in entries or ():
        map_key = str(entry[0]).strip()
        name = str(entry[1] or "").strip()
        if not map_key or map_key in seen:
            continue
        seen.add(map_key)
        tiles.append((map_key, name))
    if not tiles:
        return None
    fingerprint = _mosaic_fingerprint([(k, "", n) for k, n in tiles], filename)
    cached = _MOSAIC_CACHE.get(fingerprint)
    if cached is not None:
        return discord.File(io.BytesIO(cached), filename=filename)
    rows = (len(tiles) + MOSAIC_COLS - 1) // MOSAIC_COLS
    canvas_w = MOSAIC_COLS * MOSAIC_TILE
    canvas_h = rows * MOSAIC_TILE
    canvas = bytearray(canvas_w * canvas_h * 4)
    for index, (map_key, name) in enumerate(tiles):
        col, row = index % MOSAIC_COLS, index // MOSAIC_COLS
        tile_x, tile_y = col * MOSAIC_TILE, row * MOSAIC_TILE
        _draw_caption(canvas, canvas_w, tile_x, tile_y, name)
        data = None
        url = await _map_image_url(stack, map_key)
        if url:
            data = await _map_image_bytes(url)
        decoded = _decode_png_rgba(data) if data else None
        if decoded is None:
            # cosmetic-only: the caption stays, the tile goes bare
            continue
        map_w, map_h, map_pixels = decoded
        art_pixels = _resample_rgba(map_w, map_h, map_pixels, MOSAIC_CREST, MOSAIC_CREST)
        _paste(
            canvas,
            canvas_w,
            tile_x + (MOSAIC_TILE - MOSAIC_CREST) // 2,
            tile_y + MOSAIC_CAPTION_Y + MOSAIC_CAPTION_H + 2,
            MOSAIC_CREST,
            MOSAIC_CREST,
            art_pixels,
        )
    png = _encode_png_rgba(canvas_w, canvas_h, bytes(canvas))
    if len(_MOSAIC_CACHE) >= _MOSAIC_CACHE_MAX:
        _MOSAIC_CACHE.pop(next(iter(_MOSAIC_CACHE)))
    _MOSAIC_CACHE[fingerprint] = png
    return discord.File(io.BytesIO(png), filename=filename)


def reset_caches() -> None:
    """Test hook — drop the in-memory caches between cases."""
    _MOSAIC_CACHE.clear()
    _URL_CACHE.clear()
    _BYTES_CACHE.clear()
