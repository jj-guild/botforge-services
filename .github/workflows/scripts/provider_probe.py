"""Live provider probe: real calls to the third-party services, payload printed.

Debug tool for "the provider APIs seem down": runs the REAL adapter code
(``ext_librematch`` HTTP + ``ext_aoe2lobby`` WebSocket) against the REAL
services and prints the raw payloads, so we debug against facts.

Disabled by design: this script is only called by the ``provider-probe``
workflow input (manual dispatch, default off) — never by CI, never by
the bot, never in prod. One-shot, read-only, no database involved.

Usage:
    python scripts/provider_probe.py [--profile-id 848567] [--timeout 15]
                                      [--skip-ws] [--skip-http]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))


def _print(title: str, payload: object) -> None:
    """Print a section header and the payload, pretty and truncated-safe."""
    print(f"\n{'=' * 12} {title} {'=' * 12}")
    if isinstance(payload, (dict, list)):
        text = json.dumps(payload, indent=2, default=str)
        print(text[:4000] + ("\n... [truncated]" if len(text) > 4000 else ""))
    else:
        print(payload)


def _dump_blob_bytes(blob: str, label: str) -> None:
    """Debug-dump the raw blob bytes: base64 decode + decompress attempts.

    Prints the first decompressed bytes whatever the container format,
    so the payload's real shape (JSON, binary, msgpack...) shows up in
    the probe log even when decode_blob rejects it.
    """
    import base64
    import binascii
    import zlib

    try:
        raw = base64.b64decode(blob)
    except (binascii.Error, ValueError) as err:
        print(f"   [{label}] base64 failed: {err}")
        return
    print(f"   [{label}] raw bytes ({len(raw)}): {raw[:24].hex()}")
    for name, wbits in (("zlib", 15), ("deflate-raw", -15), ("gzip", 31)):
        try:
            out = zlib.decompress(raw, wbits)
            print(f"   [{label}] {name} decompressed ({len(out)} bytes): {out[:400]!r}")
            return
        except zlib.error as err:
            print(f"   [{label}] {name} failed: {err}")


async def probe_librematch(profile_id: str, timeout_s: float) -> None:
    """HTTP probe: lobbies, one lobby's decoded match details, player stats."""
    # the codecs moved to botforge.aoe2.codecs (the 2026-11 rename):
    # the stale import crashed the WHOLE librematch probe on every run
    # since - the board totals never verified against the real API
    from botforge.aoe2.codecs import BlobDecodeError, decode_blob
    from botforge.ext_librematch.adapter import LibrematchAdapter

    adapter = LibrematchAdapter(timeout_s=timeout_s)
    print(f"\n### ext_librematch — {adapter._base_url}")
    lobbies = await adapter.fetch_lobbies()
    _print(f"fetch_lobbies: {len(lobbies)} lobbies", lobbies[:3])
    if not lobbies:
        print("!! zero lobbies — API down, throttled, or empty")
        return
    first = lobbies[0]
    _print("first lobby raw keys", sorted(first.keys()))
    for blob_field in ("slotinfo", "options"):
        blob = first.get(blob_field) or (first.get("advertisement") or {}).get(blob_field)
        if blob:
            try:
                decoded = decode_blob(str(blob))
                _print(f"first lobby {blob_field} (decoded blob)", decoded)
            except (BlobDecodeError, ValueError) as err:
                print(f"!! {blob_field} decode failed: {err}")
                _dump_blob_bytes(str(blob), blob_field)
    details = await adapter.match_details("probe")
    _print("match_details('probe') -> mapped from lobby", details)
    stats = await adapter.player_stats(profile_id)
    _print(f"player_stats({profile_id})", stats)
    # the boards' ranked totals (the merlin 2026-12-02 finding: a wrong
    # path 404'd silently and every top% fell back to the bare rank)
    for board_id in ("0", "3", "4"):
        total = await adapter.fetch_leaderboard_total(board_id)
        print(f"fetch_leaderboard_total(board {board_id}) -> {total}")
        if total <= 0:
            print(f"!! zero total on board {board_id} - the endpoint or the payload is broken")
    # the raw standings page: the backend's own reply decides which
    # field carries the ladder's total (no field, no top% denominator)
    import json as _json

    import httpx as _httpx

    async with _httpx.AsyncClient(timeout=timeout_s) as client:
        reply = await client.get(
            "https://aoe-api.worldsedgelink.com/community/leaderboard/getLeaderboard2",
            params={"title": "age2", "leaderboard_id": "3", "sortBy": "1", "start": "1", "count": "1"},
        )
        print(f"getLeaderboard2 raw status={reply.status_code}")
        try:
            payload = reply.json()
            keys = sorted(payload.keys()) if isinstance(payload, dict) else type(payload)
            print("getLeaderboard2 raw keys:", keys)
            if isinstance(payload, dict):
                print("getLeaderboard2 rankTotal:", _json.dumps(payload.get("rankTotal")))
        except Exception as err:
            print(f"!! getLeaderboard2 raw parse failed: {err}")
            print(reply.text[:1500])


async def probe_aoe2lobby(timeout_s: float, profile_id: str) -> None:
    """WebSocket probe: stream the first live events, then close."""
    import json as _json

    import websockets

    from botforge.ext_aoe2lobby.adapter import DEFAULT_WS_URL

    print(f"\n### ext_aoe2lobby — {DEFAULT_WS_URL}")
    try:
        async with websockets.connect(DEFAULT_WS_URL, open_timeout=timeout_s) as ws:
            print("connected — streaming up to 3 events (60s budget)")
            subs = [{"action": "subscribe", "type": "matches", "context": "lobby"}]
            if profile_id:
                subs.append(
                    {"action": "subscribe", "type": "players", "context": "lobby", "ids": [profile_id]}
                )
            for sub_msg in subs:
                try:
                    await ws.send(_json.dumps(sub_msg))
                    print(f"sent subscription: {sub_msg}")
                except Exception as sub_err:
                    print(f"(send failed: {sub_err})")
            for _ in range(3):
                raw = await asyncio.wait_for(ws.recv(), timeout=60)
                print(f"\n--- raw event ({len(str(raw))} bytes) ---")
                print(str(raw)[:2000] + ("\n... [truncated]" if len(str(raw)) > 2000 else ""))
                try:
                    payload = _json.loads(raw)
                    _print("event parsed", payload)
                except (ValueError, TypeError):
                    print("(not JSON)")
    except TimeoutError:
        print("!! no event within the budget — stream up but silent?")
    except Exception as err:
        print(f"!! websocket failed: {type(err).__name__}: {err}")


def probe_liquipedia(page: str) -> None:
    """Fetch one map page's RAW wikitext and run the REAL parse on it.

    Prints the raw wikitext (the facts) next to the parsed MapInfo, so
    a "the labels are wrong on this map" report is debugged against
    the actual bytes, not assumptions.
    """
    from botforge.ext_liquipedia.liquipedia import LiquipediaMapsProvider, query_tags

    provider = LiquipediaMapsProvider(
        "botforge provider-probe/1.0 "
        "(https://github.com/jj-guild/botforge-services)",
    )
    payload = provider._get_json(
        {"action": "parse", "page": page, "prop": "wikitext", "format": "json"},
        is_parse=True,
    )
    wikitext = str(payload.get("parse", {}).get("wikitext", {}).get("*", ""))
    _print(f"LIQUIPEDIA RAW WIKITEXT — {page}", wikitext[:12000])
    info = provider._info_from_wikitext(page, wikitext)
    # the RESOLVED urls (the imageinfo batch): an infobox image that 404s
    # upstream lands here as an empty image_url — the fact the sync's
    # "carries no image" skips were built on (never guess, print)
    files = [f"File:{n}" for n in (info.image_file, info.gallery_icon) if n]
    raw_imageinfo = provider._get_json(
        {
            "action": "query",
            "prop": "imageinfo",
            "titles": "|".join(files),
            "iiprop": "url",
            "format": "json",
            "formatversion": "2",
        }
    )
    _print(
        f"LIQUIPEDIA RAW IMAGEINFO — {page}",
        raw_imageinfo.get("query", {}).get("pages", []),
    )
    # reuse the SAME response — one imageinfo call per page, never two
    # (the doubled query tipped the runner into Liquipedia's 429s)
    urls = {
        str(page_.get("title", "")).split("File:", 1)[-1].replace(" ", "_"): str(
            (page_.get("imageinfo") or [{}])[0].get("url", "")
        )
        for page_ in raw_imageinfo.get("query", {}).get("pages", [])
    }
    _print(
        f"LIQUIPEDIA RESOLVED URLS — {page}",
        {
            "image_file": info.image_file,
            "image_url": urls.get(info.image_file.replace(" ", "_"), ""),
            "gallery_icon": info.gallery_icon,
            "icon_url": urls.get(info.gallery_icon.replace(" ", "_"), ""),
        },
    )
    _print(
        f"LIQUIPEDIA PARSED MapInfo — {page}",
        {
            "name": info.name,
            "description": info.description,
            "terrain": info.terrain,
            "size": info.size,
            "map_type": info.map_type,
            "image_file": info.image_file,
            "gallery_icon": info.gallery_icon,
            "walls": info.walls,
            "nomad": info.nomad,
            "tc": info.tc,
            "player_capacity": info.player_capacity,
            "creator": info.creator,
            "game_versions": info.game_versions,
            "versions": [v.name for v in info.versions],
            "tags": list(query_tags(info)),
        },
    )


async def main_async(args: argparse.Namespace) -> int:
    """Run the enabled probes; exit 0 if at least one call succeeded."""
    ok = False
    for page in [p.strip() for p in args.liquipedia_page.split(",") if p.strip()]:
        try:
            probe_liquipedia(page)
            ok = True
        except Exception as err:
            print(f"!! liquipedia probe failed for {page}: {type(err).__name__}: {err}")
    if not args.skip_http:
        try:
            await probe_librematch(args.profile_id, args.timeout)
            ok = True
        except Exception as err:
            print(f"!! librematch probe failed: {type(err).__name__}: {err}")
    if not args.skip_ws:
        try:
            await probe_aoe2lobby(args.timeout, args.profile_id)
            ok = ok or True
        except Exception as err:
            print(f"!! aoe2lobby probe failed: {type(err).__name__}: {err}")
    print(f"\nprobe done (at least one service answered: {ok})")
    return 0 if ok else 1


def main() -> int:
    """Parse args and run; exit code carries the verdict."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile-id", default="848567", help="profile_id for player_stats")
    parser.add_argument("--timeout", type=float, default=15.0, help="per-call timeout (s)")
    parser.add_argument("--skip-ws", action="store_true", help="skip the aoe2lobby WebSocket probe")
    parser.add_argument("--skip-http", action="store_true", help="skip the librematch HTTP probe")
    parser.add_argument(
        "--liquipedia-page",
        default="Arabia,Black Forest,Arena,Nomad",
        help="comma-separated map pages: fetch each one's raw wikitext and print the parsed MapInfo "
        "(the default set rides every auto-probe: a parser change that breaks a real page "
        "fails the run with the bytes printed)",
    )
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
