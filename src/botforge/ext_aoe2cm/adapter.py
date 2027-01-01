"""ext-aoe2cm live adapter: the aoe2cm preset API (civ draft pools).

The civ draft pool generator over the community aoe2cm service
(``https://cm.aoe2.se`` beta, ``https://aoe2cm.net`` prod): ONE
operation — ``generate_pool_preset`` — which draws a random civ pool
from a base preset's pool and publishes it as a new preset the two
players draft from (aoe2cm renders the draft room itself; the room's
ownership stays with the players, no socket rides here).

The pool rides the preset's ``encodedCivilisations`` hex bitmask over
the aoe2cm civ order (plus the declared ``extra_civs`` additions,
names the upstream table resolves) (verified live 2026-12-09: the beta base AWLvw
decodes to the 45 DE civs minus Indians — bit 12 — plus Armenians and
Georgians at bits 44/45; the six Chronicles-only civs — Achaemenids,
Athenians, Spartans, Macedonians, Thracians, Puru — sit at bits 46+ and
never ride a pool: they only play with the Chronicles mod, never on the
1v1 ladder, so the base mask does not carry them and the declared
additions never name them). The civ order rides the
upstream ``constants.ts`` (``CIVILISATION_NAMES``, 63 civs); the
2026-12 free tier ends at Hindustanis (``LAST_FREE_INDEX``), the free
rework of the removed Indians, and ``MAX_PAID_CIVS`` caps the paid
ones per draw. Beta or prod is DATA:
the base preset URL carries the host, never the code.

Typed errors (the caller degrades, the adapter never retries):
``Aoe2cmUnreachableError`` (transport), ``Aoe2cmPresetNotFoundError`` (404),
``Aoe2cmPoolTooSmallError`` (the draw exceeds the pool),
``Aoe2cmUnsupportedShapeError`` (multi-pool or undecodable presets),
``Aoe2cmCreationRefusedError`` (the POST answer),
``Aoe2cmUnknownCivError`` (a declared addition no upstream entry
matches).
"""

from __future__ import annotations

import logging
import random
import re
import secrets
from collections.abc import Sequence
from typing import Any
from urllib.parse import urlparse

import httpx

from botforge.core_process.provider_endpoints import provider_url

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = provider_url("aoe2cm", "api_url")
PRESET_PATH = "/api/preset/"
PRESET_NEW_PATH = "/api/preset/new"
DEFAULT_CIV_COUNT = 15
# The 2026-12 free tier: every civ up to and including Hindustanis
# plays without a DLC - the three Indian civs (Bengalis, Dravidians,
# Gurjaras at 39/40/41) and Hindustanis itself (42), the free rework
# of the removed Indians; beyond it the civs ask the player's wallet
# (Romans, Armenians, Georgians, then the Chronicles and 2026 civs).
# The tiering is DATA about the game, not about the pool.
LAST_FREE_INDEX = 42
# A draft pool carries at most this many paid civs; the excess ones
# reroll into the free tier (one draft never asks a player's wallet
# four times).
MAX_PAID_CIVS = 3
# The civ order rides the upstream constants.ts (aoe2cm's own order,
# verified 2026-12-10); the names serve display only - aoe2cm renders
# the room itself, the answer carries the indices regardless.
CIVILISATION_NAMES: tuple[str, ...] = (
    "Aztecs", "Berbers", "Britons", "Burmese", "Byzantines", "Celts",
    "Chinese", "Ethiopians", "Franks", "Goths", "Huns", "Incas",
    "Indians", "Italians", "Japanese", "Khmer", "Koreans", "Magyars",
    "Malay", "Malians", "Mayans", "Mongols", "Persians", "Portuguese",
    "Saracens", "Slavs", "Spanish", "Teutons", "Turks", "Vietnamese",
    "Vikings", "Bulgarians", "Cumans", "Lithuanians", "Tatars",
    "Burgundians", "Sicilians", "Bohemians", "Poles", "Bengalis",
    "Dravidians", "Gurjaras", "Hindustanis", "Romans", "Armenians",
    "Georgians", "Achaemenids", "Athenians", "Spartans", "Shu", "Wu",
    "Wei", "Jurchens", "Khitans", "Macedonians", "Thracians", "Puru",
    "Mapuche", "Muisca", "Tupi", "Danes", "Saxons", "Varangians",
)

_PRESET_ID_RE = re.compile(r"/preset/([^/?#]+)")


class Aoe2cmError(Exception):
    """Base of the adapter's typed errors (the caller degrades)."""

    code = "AOE2CM_ERROR"


class Aoe2cmUnreachableError(Aoe2cmError):
    """The upstream transport failed (network, DNS, timeout)."""

    code = "AOE2CM_UNREACHABLE"


class Aoe2cmPresetNotFoundError(Aoe2cmError):
    """The base preset does not exist on the host the URL carries."""

    code = "AOE2CM_PRESET_NOT_FOUND"


class Aoe2cmPoolTooSmallError(Aoe2cmError):
    """The draw exceeds the base pool (fewer civs than civ_count)."""

    code = "AOE2CM_POOL_TOO_SMALL"


class Aoe2cmUnsupportedShapeError(Aoe2cmError):
    """The preset's pool shape is not one the generator reads."""

    code = "AOE2CM_UNSUPPORTED_SHAPE"


class Aoe2cmCreationRefusedError(Aoe2cmError):
    """The upstream refused the new preset (status or answer)."""

    code = "AOE2CM_CREATION_REFUSED"


class Aoe2cmUnknownCivError(Aoe2cmError):
    """A declared civ name matches no entry of the upstream table."""

    code = "AOE2CM_UNKNOWN_CIV"


def decode_pool_mask(encoded: str) -> int:
    """Decode the pool's hex bitmask (``"3fffffffefff"`` -> the int)."""
    try:
        return int(str(encoded).strip(), 16)
    except ValueError as exc:
        raise Aoe2cmUnsupportedShapeError(f"the pool mask {encoded!r} is not hex") from exc


def encode_pool_mask(mask: int) -> str:
    """Encode the pool's bitmask back to the upstream's hex string."""
    return format(int(mask), "x")


def parse_preset_url(url: str, default_base: str = DEFAULT_BASE_URL) -> tuple[str, str]:
    """Split a preset reference into ``(host, preset_id)``.

    A full URL (``https://cm.aoe2.se/preset/AWLvw``) carries its host —
    beta or prod is data, never code; a bare preset id resolves against
    the declared default host.
    """
    text = str(url or "").strip()
    if "://" not in text:
        return str(default_base or DEFAULT_BASE_URL).rstrip("/"), text
    parsed = urlparse(text)
    match = _PRESET_ID_RE.search(parsed.path or "")
    return f"{parsed.scheme}://{parsed.netloc}", match.group(1) if match else ""


def _pool_mask_of(preset: dict[str, Any]) -> tuple[str, int]:
    """Read the pool mask: the legacy key or the single default pool.

    Returns ``(carrier, mask)`` — the carrier names where the mask
    rides (``"legacy"`` or ``"pools"``) so the write path restores the
    drawn mask where it was read from; a multi-pool preset is
    unsupported (the draft room draws one flat pool).
    """
    encoded = preset.get("encodedCivilisations")
    if isinstance(encoded, str) and encoded.strip():
        return "legacy", decode_pool_mask(encoded)
    pools = preset.get("pools")
    if isinstance(pools, list) and len(pools) == 1 and isinstance(pools[0], dict):
        encoded = pools[0].get("encodedCivilisations")
        if isinstance(encoded, str) and encoded.strip():
            return "pools", decode_pool_mask(encoded)
    raise Aoe2cmUnsupportedShapeError(
        "only the legacy mask and the single default pool are supported"
    )


def _resolve_extra_civs(extra_civs: Sequence[str]) -> set[int]:
    """Resolve the declared pool additions to upstream indices (typed door).

    The names ride the tournament's data (the mod's declared setting);
    the upstream ``CIVILISATION_NAMES`` table is the only vocabulary -
    a name it does not carry refuses the whole draw rather than
    silently drafting a civ that does not exist.
    """
    indices: set[int] = set()
    for name in extra_civs:
        try:
            indices.add(CIVILISATION_NAMES.index(str(name)))
        except ValueError as exc:
            raise Aoe2cmUnknownCivError(f"the civ {name!r} does not exist on aoe2cm") from exc
    return indices


def cap_paid_civs(
    drawn: list[int],
    *,
    pool: list[int],
    rng: random.Random,
    max_paid: int = MAX_PAID_CIVS,
) -> list[int]:
    """Reroll the paid civs beyond the cap into the free tier.

    The draw answers the tournament's wallet rule (2026-12): a pool
    may carry at most ``max_paid`` civs from beyond ``LAST_FREE_INDEX``
    — the excess ones reroll into free civs the pool still holds (the
    first paid civs of the draw's order stay, the rest redraw). The
    whole decision rides the caller's recorded seed: a fixed seed
    replays the rerolled pool too.
    """
    paid = [index for index in drawn if index > LAST_FREE_INDEX]
    if len(paid) <= max_paid:
        return list(drawn)
    keep = set(paid[:max_paid])
    taken = set(drawn)
    free_available = [
        index for index in pool if index <= LAST_FREE_INDEX and index not in taken
    ]
    needed = len(paid) - max_paid
    if len(free_available) < needed:
        raise Aoe2cmPoolTooSmallError(
            f"the free tier holds {len(free_available)} spare civs - fewer than the {needed} rerolled"
        )
    queue = list(rng.sample(free_available, needed))
    capped: list[int] = []
    for index in drawn:
        if index > LAST_FREE_INDEX and index not in keep:
            capped.append(queue.pop(0))
        else:
            capped.append(index)
    return capped


class Aoe2cmAdapter:
    """HTTP client for the aoe2cm preset API (civ draft pools).

    The provider seam's aoe2cm door: the callers hand data (the base
    preset URL), the adapter draws and publishes the pool preset and
    answers plain data — ``{preset_id, url, civs, seed}`` — with typed
    errors when the upstream fails. The drawn ``civs`` ride the aoe2cm
    civ order (indices; the display names land with the verified name
    table).
    """

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        timeout_s: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self._timeout_s = timeout_s
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        """One identified HTTP client (custom User-Agent, #277)."""
        from botforge.core.upstream_identity import project_user_agent

        return httpx.AsyncClient(
            timeout=self._timeout_s,
            transport=self._transport,
            headers={"User-Agent": project_user_agent()},
        )

    async def fetch_preset(self, host: str, preset_id: str) -> dict[str, Any]:
        """GET ``/api/preset/<id>`` — the base preset's payload."""
        async with self._client() as client:
            try:
                reply = await client.get(
                    f"{(host or self._base_url).rstrip("/")}{PRESET_PATH}{preset_id}"
                )
            except httpx.HTTPError as exc:
                raise Aoe2cmUnreachableError(f"the aoe2cm fetch failed: {exc}") from exc
        if reply.status_code == 404:
            raise Aoe2cmPresetNotFoundError(f"preset {preset_id!r} does not exist")
        if reply.status_code >= 400:
            raise Aoe2cmUnreachableError(f"the aoe2cm fetch failed: status {reply.status_code}")
        try:
            payload = reply.json()
        except ValueError as exc:
            raise Aoe2cmUnsupportedShapeError("the preset answer is not JSON") from exc
        if not isinstance(payload, dict):
            raise Aoe2cmUnsupportedShapeError("the preset answer is not an object")
        return payload

    async def create_preset(self, host: str, preset: dict[str, Any]) -> str:
        """POST ``/api/preset/new`` — publish the drawn preset."""
        async with self._client() as client:
            try:
                reply = await client.post(
                    f"{(host or self._base_url).rstrip("/")}{PRESET_NEW_PATH}",
                    json={"preset": preset},
                )
            except httpx.HTTPError as exc:
                raise Aoe2cmUnreachableError(f"the aoe2cm creation failed: {exc}") from exc
        if reply.status_code >= 400:
            raise Aoe2cmCreationRefusedError(f"the aoe2cm creation failed: status {reply.status_code}")
        try:
            payload = reply.json()
        except ValueError as exc:
            raise Aoe2cmCreationRefusedError("the creation answer is not JSON") from exc
        block = payload if isinstance(payload, dict) else {}
        preset_id = str(block.get("presetId") or "")
        if not preset_id:
            raise Aoe2cmCreationRefusedError("the creation answer carries no preset id")
        return preset_id

    async def generate_pool_preset(
        self,
        base_preset_url: str,
        *,
        civ_count: int = DEFAULT_CIV_COUNT,
        name: str,
        seed: str | None = None,
        extra_civs: Sequence[str] = (),
    ) -> dict[str, Any]:
        """Draw ``civ_count`` civs from the base pool, publish the preset.

        The draw is uniform over the base pool's set bits plus the
        declared ``extra_civs`` (names the upstream table resolves -
        an unknown name refuses before any network rides), then the
        paid-civ cap rerolls the excess beyond ``MAX_PAID_CIVS`` into
        the free tier (the 2026-12 wallet rule); the RNG is seeded (a
        fixed seed replays the same pool, rerolls included, and the
        answer's seed records the draw). ``turns`` and
        ``categoryLimits`` ride the new preset verbatim — only the pool
        mask and the name change. The answer: ``{"preset_id", "url",
        "civs" (indices over the aoe2cm civ order), "civ_names", "seed"}``.
        """
        extras = _resolve_extra_civs(extra_civs)
        host, preset_id = parse_preset_url(base_preset_url, self._base_url)
        if not preset_id:
            raise Aoe2cmPresetNotFoundError(f"the URL {base_preset_url!r} carries no preset id")
        preset = await self.fetch_preset(host, preset_id)
        carrier, mask = _pool_mask_of(preset)
        pool = sorted(
            {index for index in range(mask.bit_length()) if (mask >> index) & 1} | extras
        )
        if len(pool) < civ_count:
            raise Aoe2cmPoolTooSmallError(
                f"the pool holds {len(pool)} civs - fewer than the {civ_count} drawn"
            )
        draw_seed = str(seed) if seed else secrets.token_hex(8)
        # S311 is waived on purpose: the draw rides a recorded seed for replay,
        # the seed itself is the crypto-random part (secrets.token_hex above).
        rng = random.Random(draw_seed)  # noqa: S311
        drawn = sorted(cap_paid_civs(rng.sample(pool, civ_count), pool=pool, rng=rng))
        drawn_mask = sum(1 << index for index in drawn)
        new_preset = dict(preset)
        new_preset.pop("presetId", None)
        new_preset["name"] = name
        if carrier == "legacy":
            new_preset["encodedCivilisations"] = encode_pool_mask(drawn_mask)
        else:
            pools = [dict(item) for item in (new_preset.get("pools") or ())]
            pools[0]["encodedCivilisations"] = encode_pool_mask(drawn_mask)
            new_preset["pools"] = pools
        new_id = await self.create_preset(host, new_preset)
        return {
            "preset_id": new_id,
            "url": f"{host.rstrip("/")}/preset/{new_id}",
            "civs": drawn,
            "civ_names": [CIVILISATION_NAMES[index] for index in drawn],
            "seed": draw_seed,
        }
