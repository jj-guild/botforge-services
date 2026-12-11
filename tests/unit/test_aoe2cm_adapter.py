"""The aoe2cm adapter's tests: the pool generator over canned payloads.

The canned preset mirrors the live beta answer of 2026-12-09 (the S5
base AWLvw: the 45-civ DE pool, alternating HOST/GUEST PICK turns, the
categoryLimits block) — no test touches the network (#508's
acceptance: everything runs over an injected transport).
"""

from __future__ import annotations

import json
import random

import httpx
import pytest

from botforge.ext_aoe2cm.adapter import (
    CIVILISATION_NAMES,
    LAST_FREE_INDEX,
    MAX_PAID_CIVS,
    Aoe2cmAdapter,
    Aoe2cmCreationRefusedError,
    Aoe2cmPoolTooSmallError,
    Aoe2cmPresetNotFoundError,
    Aoe2cmUnreachableError,
    Aoe2cmUnknownCivError,
    Aoe2cmUnsupportedShapeError,
    cap_paid_civs,
    decode_pool_mask,
    encode_pool_mask,
    parse_preset_url,
)

BASE_URL = "https://cm.aoe2.se"
BASE_PRESET_URL = f"{BASE_URL}/preset/AWLvw"

# The live AWLvw answer's shape (verified 2026-12-09): 45 DE civs —
# every bit set from 0 to 45 except bit 12 (Indians), bits 44/45 the
# two newest DE civs, bits 46+ the Chronicles era the pool never draws.
CANNED_PRESET: dict = {
    "name": "Test",
    "presetId": "AWLvw",
    "encodedCivilisations": "3fffffffefff",
    "turns": [
        {
            "id": 0,
            "player": "HOST",
            "action": "PICK",
            "exclusivity": "GLOBAL",
            "hidden": False,
            "executingPlayer": 0,
            "parallel": False,
            "categories": ["default"],
        },
        {
            "id": 1,
            "player": "GUEST",
            "action": "PICK",
            "exclusivity": "GLOBAL",
            "hidden": False,
            "executingPlayer": 1,
            "parallel": False,
            "categories": ["default"],
        },
    ],
    "categoryLimits": {"pick": {}, "ban": {}},
}


class _PresetTransport(httpx.AsyncBaseTransport):
    """Serve the canned GET, capture the POST body, answer one id."""

    def __init__(
        self,
        preset: dict,
        created_id: str = "abCdE",
        create_status: int = 200,
        create_answer: dict | None = None,
        get_status: int = 200,
    ) -> None:
        self._preset = preset
        self._created_id = created_id
        self._create_status = create_status
        self._create_answer = create_answer
        self._get_status = get_status
        self.requests: list[httpx.Request] = []
        self.created_bodies: list[dict] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.method == "GET":
            if self._get_status != 200:
                return httpx.Response(self._get_status, json={})
            return httpx.Response(200, json=self._preset)
        self.created_bodies.append(json.loads(request.content.decode("utf-8")))
        if self._create_status != 200:
            return httpx.Response(self._create_status, json={})
        answer = (
            self._create_answer
            if self._create_answer is not None
            else {"status": "ok", "presetId": self._created_id}
        )
        return httpx.Response(200, json=answer)


class _FailingTransport(httpx.AsyncBaseTransport):
    """Every call dies on the transport (the unreachable upstream)."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("the canned network is down", request=request)


def _adapter(transport: httpx.AsyncBaseTransport) -> Aoe2cmAdapter:
    return Aoe2cmAdapter(base_url=BASE_URL, transport=transport)


@pytest.mark.asyncio
async def test_the_mask_round_trip_survives_the_upstream_format() -> None:
    """decode/encode mirror the upstream's bare lowercase hex."""
    assert decode_pool_mask("3fffffffefff") == 0x3FFFFFFFEFFF
    assert encode_pool_mask(0x3FFFFFFFEFFF) == "3fffffffefff"
    assert encode_pool_mask(sum(1 << i for i in (0, 3, 44, 45))) == "300000000009"
    with pytest.raises(Aoe2cmUnsupportedShapeError):
        decode_pool_mask("not-hex")


@pytest.mark.asyncio
async def test_parse_preset_url_splits_the_host_and_the_id() -> None:
    """The URL carries the host (beta or prod is data); a bare id defaults."""
    assert parse_preset_url(BASE_PRESET_URL) == (BASE_URL, "AWLvw")
    assert parse_preset_url("https://aoe2cm.net/preset/pGWoJ") == (
        "https://aoe2cm.net",
        "pGWoJ",
    )
    assert parse_preset_url("AWLvw", BASE_URL) == (BASE_URL, "AWLvw")
    host, preset_id = parse_preset_url("https://cm.aoe2.se/other/path")
    assert (host, preset_id) == (BASE_URL, "")


def test_the_civilisation_names_ride_the_upstream_order() -> None:
    """63 names in aoe2cm's own order (the upstream constants.ts)."""
    assert len(CIVILISATION_NAMES) == 63
    assert CIVILISATION_NAMES[0] == "Aztecs"
    assert CIVILISATION_NAMES[12] == "Indians", "the removed civ keeps its bit"
    assert CIVILISATION_NAMES[LAST_FREE_INDEX] == "Hindustanis", (
        "the free tier ends at the Indians' free rework"
    )
    assert CIVILISATION_NAMES[LAST_FREE_INDEX + 1] == "Romans"
    assert CIVILISATION_NAMES[44] == "Armenians"
    assert CIVILISATION_NAMES[62] == "Varangians"


def test_cap_paid_civs_keeps_the_first_paid_and_rerolls_the_rest() -> None:
    """The pure cap: over-cap paid civs reroll, under-cap draws ride verbatim."""
    pool = [index for index in range(48) if index != 12]
    rng = random.Random("cap-30")  # noqa: S311 - a recorded draw seed, never a secret
    raw = rng.sample(pool, 15)
    assert len([index for index in raw if index > LAST_FREE_INDEX]) == 4
    capped = cap_paid_civs(raw, pool=pool, rng=rng)
    assert len([index for index in capped if index > LAST_FREE_INDEX]) == MAX_PAID_CIVS
    assert set(capped) <= set(pool)
    replay = random.Random("cap-30")  # noqa: S311 - a recorded draw seed, never a secret
    assert cap_paid_civs(replay.sample(pool, 15), pool=pool, rng=replay) == capped
    # an under-cap draw rides verbatim
    free = [0, 1, 2, 3, 4]
    assert cap_paid_civs(free, pool=pool, rng=random.Random("x")) == free  # noqa: S311


@pytest.mark.asyncio
async def test_generate_draws_the_pool_and_publishes_the_preset() -> None:
    """The full flow: GET the base, draw the pool, POST the new preset."""
    transport = _PresetTransport(CANNED_PRESET)
    result = await _adapter(transport).generate_pool_preset(
        BASE_PRESET_URL, civ_count=15, name="AOE Pong - table 1", seed="seed-1"
    )
    assert result["preset_id"] == "abCdE"
    assert result["url"] == f"{BASE_URL}/preset/abCdE"
    assert result["seed"] == "seed-1"
    civs = result["civs"]
    assert len(civs) == 15
    assert civs == sorted(civs), "the drawn civs render as a sorted index list"
    assert 12 not in civs, "Indians (bit 12) never enter a pool the base does not carry"
    assert 46 not in civs and 47 not in civs, "the Chronicles era never rides the draw"
    assert all((0x3FFFFFFFEFFF >> index) & 1 for index in civs), (
        "every drawn civ sits in the base pool"
    )
    assert result["civ_names"] == [CIVILISATION_NAMES[index] for index in civs], (
        "the answer carries the civ names for display"
    )
    # the POST body: same turns, same categoryLimits, the drawn mask, the name
    assert len(transport.created_bodies) == 1
    posted = transport.created_bodies[0]["preset"]
    assert posted["name"] == "AOE Pong - table 1"
    assert "presetId" not in posted
    assert posted["turns"] == CANNED_PRESET["turns"]
    assert posted["categoryLimits"] == CANNED_PRESET["categoryLimits"]
    drawn_mask = decode_pool_mask(posted["encodedCivilisations"])
    assert [index for index in range(drawn_mask.bit_length()) if (drawn_mask >> index) & 1] == civs


@pytest.mark.asyncio
async def test_a_fixed_seed_replays_the_same_pool() -> None:
    """A fixed seed replays the draw (the acceptance of #508)."""
    first = await _adapter(_PresetTransport(CANNED_PRESET)).generate_pool_preset(
        BASE_PRESET_URL, civ_count=15, name="replay", seed="fixed-seed"
    )
    second = await _adapter(_PresetTransport(CANNED_PRESET)).generate_pool_preset(
        BASE_PRESET_URL, civ_count=15, name="replay", seed="fixed-seed"
    )
    assert first["civs"] == second["civs"]
    other = await _adapter(_PresetTransport(CANNED_PRESET)).generate_pool_preset(
        BASE_PRESET_URL, civ_count=15, name="replay", seed="another-seed"
    )
    assert other["civs"] != first["civs"], "two seeds draw two different pools"


@pytest.mark.asyncio
async def test_the_paid_civ_cap_rerolls_the_excess_into_free_civs() -> None:
    """A draw over the paid cap rerolls the excess into the free tier."""
    # a base pool that also carries the Chronicles bits rides five paid civs;
    # "cap-30" draws four of them raw and the fourth rerolls into a free spare
    carry = dict(CANNED_PRESET, encodedCivilisations="ffffffffefff")
    transport = _PresetTransport(carry)
    result = await _adapter(transport).generate_pool_preset(
        BASE_PRESET_URL, civ_count=15, name="capped", seed="cap-30"
    )
    civs = result["civs"]
    assert civs == [1, 3, 4, 7, 10, 11, 14, 18, 19, 36, 39, 40, 43, 46, 47]
    paid = [index for index in civs if index > LAST_FREE_INDEX]
    assert len(paid) == MAX_PAID_CIVS, "the wallet rule holds the paid civs at three"
    assert all((0xFFFFFFFFEFFF >> index) & 1 for index in civs), (
        "every rerolled civ still sits in the base pool"
    )
    posted = transport.created_bodies[0]["preset"]
    drawn_mask = decode_pool_mask(posted["encodedCivilisations"])
    assert [index for index in range(drawn_mask.bit_length()) if (drawn_mask >> index) & 1] == civs
    replay = await _adapter(_PresetTransport(carry)).generate_pool_preset(
        BASE_PRESET_URL, civ_count=15, name="capped", seed="cap-30"
    )
    assert replay["civs"] == civs, "the seed replays the rerolled pool too"


@pytest.mark.asyncio
async def test_the_declared_additions_ride_the_pool_and_the_cap() -> None:
    """The declared additions extend the pool; the wallet rule still holds."""
    # three free civs on the mask, six declared additions (one a mask
    # duplicate): "add-2" draws four paid raw, the cap rerolls the excess
    # into the free tier and the union never carries a civ twice
    small = dict(CANNED_PRESET, encodedCivilisations="7")
    extras = ("Aztecs", "Shu", "Wu", "Wei", "Jurchens", "Khitans")
    transport = _PresetTransport(small)
    result = await _adapter(transport).generate_pool_preset(
        BASE_PRESET_URL, civ_count=5, name="extended", seed="add-2", extra_civs=extras
    )
    civs = result["civs"]
    assert civs == [0, 2, 49, 51, 53]
    assert result["civ_names"] == ["Aztecs", "Britons", "Shu", "Wei", "Khitans"]
    assert all(index in {0, 1, 2, 49, 50, 51, 52, 53} for index in civs), (
        "every drawn civ sits in the mask-plus-additions pool"
    )
    paid = [index for index in civs if index > LAST_FREE_INDEX]
    assert len(paid) == MAX_PAID_CIVS, "the wallet rule holds over the additions too"
    posted = transport.created_bodies[0]["preset"]
    drawn_mask = decode_pool_mask(posted["encodedCivilisations"])
    assert [index for index in range(drawn_mask.bit_length()) if (drawn_mask >> index) & 1] == civs
    replay = await _adapter(_PresetTransport(small)).generate_pool_preset(
        BASE_PRESET_URL, civ_count=5, name="extended", seed="add-2", extra_civs=extras
    )
    assert replay["civs"] == civs, "the seed replays the extended pool too"


@pytest.mark.asyncio
async def test_an_unknown_addition_refuses_before_any_network() -> None:
    """A declared name the upstream table does not carry: the typed door."""
    transport = _PresetTransport(CANNED_PRESET)
    with pytest.raises(Aoe2cmUnknownCivError):
        await _adapter(transport).generate_pool_preset(
            BASE_PRESET_URL,
            civ_count=15,
            name="unknown",
            seed="x",
            extra_civs=("Atlanteans",),
        )
    assert transport.requests == [], "the refusal rides before the fetch"
    assert transport.created_bodies == [], "nothing was ever posted"


@pytest.mark.asyncio
async def test_two_undirected_calls_draw_two_different_pools() -> None:
    """No seed: the adapter draws fresh (and records the seed it used)."""
    first = await _adapter(_PresetTransport(CANNED_PRESET)).generate_pool_preset(
        BASE_PRESET_URL, civ_count=15, name="draw one"
    )
    second = await _adapter(_PresetTransport(CANNED_PRESET)).generate_pool_preset(
        BASE_PRESET_URL, civ_count=15, name="draw two"
    )
    assert first["seed"] and second["seed"] and first["seed"] != second["seed"]
    assert first["civs"] != second["civs"]


@pytest.mark.asyncio
async def test_a_pool_smaller_than_the_draw_refuses() -> None:
    """Fewer pool civs than the draw: the typed door, never a short draw."""
    small = dict(CANNED_PRESET, encodedCivilisations="f")  # 4 civs
    with pytest.raises(Aoe2cmPoolTooSmallError):
        await _adapter(_PresetTransport(small)).generate_pool_preset(
            BASE_PRESET_URL, civ_count=15, name="too small"
        )


@pytest.mark.asyncio
async def test_a_pool_without_spare_free_civs_refuses_the_capped_draw() -> None:
    """The free tier cannot cover the reroll: the typed door, never a bent draw."""
    # one free civ + five paid ones: the 6-draw IS the pool, no spare free civ exists
    scarce = dict(CANNED_PRESET, encodedCivilisations="f80000000001")
    for seed in ("scarce-1", "scarce-2", "scarce-3"):
        with pytest.raises(Aoe2cmPoolTooSmallError):
            await _adapter(_PresetTransport(scarce)).generate_pool_preset(
                BASE_PRESET_URL, civ_count=6, name="scarce", seed=seed
            )


@pytest.mark.asyncio
async def test_a_multi_pool_preset_is_unsupported() -> None:
    """The draft room draws one flat pool; multi-pool presets refuse."""
    multi = dict(
        CANNED_PRESET,
        pools=[
            {"id": "a", "name": "pool a", "encodedCivilisations": "ff"},
            {"id": "b", "name": "pool b", "encodedCivilisations": "f0"},
        ],
    )
    multi.pop("encodedCivilisations", None)
    with pytest.raises(Aoe2cmUnsupportedShapeError):
        await _adapter(_PresetTransport(multi)).generate_pool_preset(
            BASE_PRESET_URL, civ_count=15, name="multi"
        )


@pytest.mark.asyncio
async def test_the_single_default_pool_shape_is_supported() -> None:
    """The pools shape with ONE default pool rides the same flow."""
    single = dict(
        CANNED_PRESET,
        pools=[
            {"id": "default", "name": "default", "encodedCivilisations": "3fffffffefff"}
        ],
    )
    single.pop("encodedCivilisations", None)
    transport = _PresetTransport(single)
    result = await _adapter(transport).generate_pool_preset(
        BASE_PRESET_URL, civ_count=5, name="pooled", seed="pools-seed"
    )
    assert len(result["civs"]) == 5
    posted = transport.created_bodies[0]["preset"]
    assert "encodedCivilisations" not in posted
    assert decode_pool_mask(posted["pools"][0]["encodedCivilisations"]) == sum(
        1 << index for index in result["civs"]
    )


@pytest.mark.asyncio
async def test_a_missing_base_preset_answers_not_found() -> None:
    """A 404 on the base fetch: the typed not-found door."""
    with pytest.raises(Aoe2cmPresetNotFoundError):
        await _adapter(_PresetTransport(CANNED_PRESET, get_status=404)).generate_pool_preset(
            BASE_PRESET_URL, civ_count=15, name="missing"
        )


@pytest.mark.asyncio
async def test_an_unreachable_upstream_answers_unreachable() -> None:
    """A dead transport: the typed unreachable door, never a crash."""
    with pytest.raises(Aoe2cmUnreachableError):
        await _adapter(_FailingTransport()).generate_pool_preset(
            BASE_PRESET_URL, civ_count=15, name="down"
        )


@pytest.mark.asyncio
async def test_a_refused_creation_answers_creation_refused() -> None:
    """A non-ok creation answer (status or shape): the typed refusal."""
    with pytest.raises(Aoe2cmCreationRefusedError):
        await _adapter(_PresetTransport(CANNED_PRESET, create_status=500)).generate_pool_preset(
            BASE_PRESET_URL, civ_count=15, name="refused"
        )
    with pytest.raises(Aoe2cmCreationRefusedError):
        await _adapter(
            _PresetTransport(CANNED_PRESET, create_answer={"status": "error"})
        ).generate_pool_preset(BASE_PRESET_URL, civ_count=15, name="refused")
