"""pong mod slice tests: consent-gated registration, locale parity, and the
no-commands surface rule (D-PONG-037)."""

from __future__ import annotations

import re
from typing import Any

import pytest

from botforge.mods.pong.grpc.contract import PongContract
from botforge.mods.pong.grpc.service import PongServiceImpl
from botforge.mods.pong.service import RegistrationService


class RecordingStore:
    """A PongStore that records upserts (in-memory)."""

    def __init__(self) -> None:
        self.players: dict[str, dict[str, Any]] = {}

    async def upsert_player(self, document: dict[str, Any]) -> None:
        self.players[str(document["_id"])] = dict(document)

    async def get_player(self, discord_id: str) -> dict[str, Any] | None:
        document = self.players.get(discord_id)
        return dict(document) if document is not None else None

    async def player_count(self) -> int:
        return len(self.players)


@pytest.fixture
def store() -> RecordingStore:
    return RecordingStore()


async def test_consent_accepted_registers_the_player(store: RecordingStore) -> None:
    """SC-PONG-001: consent accepted -> the player is stored REGISTERED."""
    service = RegistrationService(store)
    result = await service.register_with_consent("guild-1", "user-1", consent=True)
    assert result["registered"] is True
    assert result["already_registered"] is False
    assert result["player"]["state"] == "registered"
    assert result["player"]["consent"] == "accepted"
    assert store.players["user-1"]["guild_id"] == "guild-1"


async def test_consent_refused_stores_nothing(store: RecordingStore) -> None:
    """SC-PONG-002: consent refused -> nothing is persisted."""
    service = RegistrationService(store)
    result = await service.register_with_consent("guild-1", "user-1", consent=False)
    assert result == {"registered": False, "consent": "refused"}
    assert store.players == {}


async def test_registration_is_idempotent(store: RecordingStore) -> None:
    """Re-registering an existing player keeps the earliest registration."""
    service = RegistrationService(store)
    first = await service.register_with_consent("guild-1", "user-1", consent=True)
    second = await service.register_with_consent("guild-1", "user-1", consent=True)
    assert second["already_registered"] is True
    assert second["player"] == first["player"]
    assert await store.player_count() == 1


async def test_status_reports_the_guild_and_player_count(store: RecordingStore) -> None:
    """The status payload feeds the home/status surfaces (mod + guild + count)."""
    service = RegistrationService(store)
    await service.register_with_consent("guild-1", "user-1", consent=True)
    status = await service.status("guild-1")
    assert status["mod"] == "pong"
    assert status["guild"] == "guild-1"
    assert status["players"] == 1


def test_impl_satisfies_the_contract() -> None:
    """The grpc implementation implements the contract (R5: the cog's seam)."""
    impl = PongServiceImpl()
    assert isinstance(impl, PongContract)


async def test_civ_preset_doors_pass_the_guild_to_the_engine() -> None:
    """The civ-preset doors resolve the engine WITH the guild (D-PONG-009).

    Pins the live crash: the two doors used to ``del guild_id`` before
    resolving the engine, so the civ-preset button died on an
    UnboundLocalError (the guild never reached the engine).
    """
    impl = PongServiceImpl()
    calls: list[str] = []

    class _StubEngine:
        async def civ_draft_base_preset(self) -> str:
            return "preset://base"

        def civ_draft_pool_additions(self) -> list[str]:
            return ["Shu"]

    def _engine(guild_id: str) -> _StubEngine:
        calls.append(guild_id)
        return _StubEngine()

    impl._engine = _engine  # type: ignore[method-assign]
    assert await impl.engine_civ_draft_base("guild-1") == "preset://base"
    assert await impl.engine_civ_draft_pool_additions("guild-1") == ["Shu"]
    assert calls == ["guild-1", "guild-1"]


def test_cog_registers_no_slash_commands() -> None:
    """D-PONG-037 (owner direction 2026-11-24): the pong cog adds NO slash
    command — the mod surface rides the core /home + /admin commands and the
    auto-generated mod menus (botforge-services#377)."""
    from botforge.mods.pong import cogs

    added: list[Any] = []

    class _Tree:
        def add_command(self, command: Any) -> None:
            added.append(command)

    class _Bot:
        tree = _Tree()

    cogs.register(_Bot(), None)  # type: ignore[arg-type]
    assert not added
    # The one declared action (config/mods/pong.views.yaml) is wired
    # instead — the wiring itself is asserted platform-side
    # (tests/unit/test_discord/test_mod_pong_cog.py): R6 keeps every
    # botforge.discord import out of the mod's tree outside its cogs.


def _flatten(mapping: dict[str, Any], prefix: str = "") -> set[tuple[str, str]]:
    """Flatten a locale YAML to ( dotted key, placeholder signature ) pairs.

    The signature is the SORTED set of the value's ``{name}`` placeholders
    - never the text around them (the translations differ, the test
    compares the seams the renderer fills).
    """
    keys: set[tuple[str, str]] = set()
    for key, value in mapping.items():
        dotted = f"{prefix}{key}"
        if isinstance(value, dict):
            keys |= _flatten(value, f"{dotted}.")
        else:
            placeholders = tuple(sorted(set(re.findall(r"\{([^{}]+)\}", str(value)))))
            keys.add((dotted, ",".join(placeholders)))
    return keys


def test_locales_fr_en_parity() -> None:
    """The fr and en catalogs expose the same keys and placeholders."""
    import yaml

    from botforge.core.services.mod_layout import default_repo_root

    conf = default_repo_root() / "modules" / "mods" / "pong" / "conf" / "locales"
    en = yaml.safe_load((conf / "en.yaml").read_text(encoding="utf-8"))
    fr = yaml.safe_load((conf / "fr.yaml").read_text(encoding="utf-8"))
    # the catalog's top key is the LOCALE (MessageCatalog's contract);
    # the mod's pong namespace rides inside it
    assert isinstance(en, dict) and isinstance(fr, dict)
    assert _flatten(en["en"]) == _flatten(fr["fr"])


def test_the_catalog_resolves_the_mod_keys() -> None:
    """The mod's locale files load through MessageCatalog (the cog's renderer).

    The catalog's top key is the LOCALE, the mod's namespace rides inside:
    a pong-keyed file loads an EMPTY catalog and every render falls back
    to the raw dotted key (the bug this test pins - the live ephemeral
    replies showed bare keys while the parity test stayed green).
    """
    from botforge.core.services.i18n import MessageCatalog
    from botforge.core.services.mod_layout import default_repo_root

    catalog = MessageCatalog(default_repo_root() / "modules" / "mods" / "pong" / "conf")
    assert catalog.render("pong.engine.setup_name", "fr", name="Test") == "Tournoi prêt : Test"
    assert catalog.render("pong.engine.setup_name", "en", name="Test") == "Tournament ready: Test"



def test_the_wired_cog_keys_resolve_in_both_locales() -> None:
    """Every literal pong.* key the cog wires must resolve (2026-12-22).

    The origin gate's refusal keys were wired with a wrong section name
    (pong.setup.* while the keys live under pong.settings.*): the render
    fell back to the bare dotted key in every locale. The guard extracts
    the literal keys the cog passes to _tr and asserts both mod locales
    carry them.
    """
    import re

    from botforge.core.services.i18n import MessageCatalog
    from botforge.core.services.mod_layout import default_repo_root

    mod_root = default_repo_root() / "modules" / "mods" / "pong"
    cog = (mod_root / "cogs" / "pong" / "__init__.py").read_text(encoding="utf-8")
    catalog = MessageCatalog(mod_root / "conf")
    pattern = r'(?<![\w.])_tr\(\s*["\']([a-z_][a-z0-9_.]*)["\']'
    for key in sorted(set(re.findall(pattern, cog))):
        if len(key) <= 2:
            continue
        for locale in ("fr", "en"):
            flat = catalog._sections.get(locale, {})
            assert key in flat, f"the cog wires {key!r} which {locale} does not carry"
