"""Unit tests for the MessageCatalog (botforge-services#110, #115).

The catalog must load the nested ``admin:`` section of the yaml
locales as dotted keys (``admin.title``) \u2014 without the flattening,
every admin key fell back to English (the \"no translation in /admin\"
bug). The lifecycle fallbacks ride as built-ins when a key is missing.
"""

from __future__ import annotations

from pathlib import Path

from botforge.core.services.i18n import DEFAULT_LOCALE, FALLBACKS, MessageCatalog

CONFIG_DIR = Path(__file__).resolve().parents[3] / "config"


def test_catalog_loads_the_real_locales() -> None:
    catalog = MessageCatalog(CONFIG_DIR)
    assert catalog.render("admin.title", "en") == "{bot} — Admin"
    assert catalog.render("admin.title", "fr") == "{bot} — Admin"
    assert catalog.render("admin.visibility_admin_hint", "fr"), "a live fr key renders"


def test_nested_sections_flatten_to_dotted_keys() -> None:
    catalog = MessageCatalog(CONFIG_DIR)
    fr = catalog._sections["fr"]
    assert fr["admin.title"], "the nested admin section flattens to admin.title"
    assert fr["admin.visibility_admin_only"], "deeply nested keys flatten too"
    assert "admin" not in fr or isinstance(fr["admin"], str)


def test_render_falls_back_to_english_for_missing_fr_keys(tmp_path: Path) -> None:
    (tmp_path / "locales").mkdir(parents=True)
    (tmp_path / "locales" / "en.yaml").write_text(
        "en:\n  admin:\n    fallback_only: the English wording\n", encoding="utf-8"
    )
    (tmp_path / "locales" / "fr.yaml").write_text("fr:\n  admin:\n    autre: valeur\n", encoding="utf-8")
    catalog = MessageCatalog(tmp_path)
    assert catalog.render("admin.fallback_only", "fr") == "the English wording"


def test_render_degrades_to_the_key_for_unknown_entries() -> None:
    catalog = MessageCatalog(CONFIG_DIR)
    assert catalog.render("admin.unknown_key", "fr") == "admin.unknown_key"


def test_render_formats_placeholders() -> None:
    catalog = MessageCatalog(CONFIG_DIR)
    rendered = catalog.render("lifecycle.policy.route", "fr", channel_id="42", previous_note="", by="7")
    assert "42" in rendered
    assert rendered == catalog.render("lifecycle.policy.route", "fr", channel_id="42", previous_note="", by="7")


def test_lifecycle_fallbacks_ride_as_builtins() -> None:
    catalog = MessageCatalog(CONFIG_DIR)
    assert catalog.render("lifecycle.stop", "en") == FALLBACKS["lifecycle.stop"]


def test_missing_directory_degrades_gracefully() -> None:
    catalog = MessageCatalog(Path("tests/unit/test_core/__nonexistent__"))
    assert catalog.render("admin.title", "fr") == "admin.title"
    assert catalog.render("lifecycle.stop", DEFAULT_LOCALE) == FALLBACKS["lifecycle.stop"]


def test_announce_keys_render_per_locale() -> None:
    catalog = MessageCatalog(CONFIG_DIR)
    assert catalog.render("announce.services_label", "fr") == "Services"
    assert catalog.render("announce.mods_label", "fr") == "Mods"


def test_section_resolves_one_prefix_with_english_fill() -> None:
    """section() is the one-loader contract: the announce strings come
    from the same catalog as /admin — no per-module yaml parsing."""
    catalog = MessageCatalog(CONFIG_DIR)
    announce_fr = catalog.section("announce", "fr")
    assert announce_fr["title"] == "{bot} — Déploiement"
    assert announce_fr["services_label"] == "Services"
    assert announce_fr["branch_label"] == "Branche"


def test_section_fills_missing_locale_keys_with_english() -> None:
    catalog = MessageCatalog(CONFIG_DIR)
    announce_en = catalog.section("announce", "en")
    announce_fr = catalog.section("announce", "fr")
    assert set(announce_fr) == set(announce_en), "both locales expose the same keys"
    assert announce_fr["ci_label"] == "Job"


def test_section_of_unknown_prefix_is_empty() -> None:
    catalog = MessageCatalog(CONFIG_DIR)
    assert catalog.section("nope", "fr") == {}


def test_guards_denied_renders_per_locale() -> None:
    catalog = MessageCatalog(CONFIG_DIR)
    assert "r\u00e9serv\u00e9e aux admins" in catalog.render("guards.denied", "fr")
    assert "reserved for bot admins" in catalog.render("guards.denied", "en")


def test_admin_visibility_options_render_per_locale() -> None:
    catalog = MessageCatalog(CONFIG_DIR)
    assert catalog.render("admin.visibility_admin_label", "fr") == "Admins uniquement"
    assert catalog.render("admin.visibility_public_hint", "fr") == "Tout le monde peut lire les logs"
    assert catalog.render("admin.channel_bot_logs", "fr") == "Logs du bot"
    assert catalog.render("admin.channel_bot_admins", "fr") == "Admins du bot"

def test_no_locale_shows_the_project_name() -> None:
    """The GitHub project name never reaches a user (owner 2026-12-01).

    BotForge is the repo's name, never the bot's: every user-facing
    string carries the bot's display name through the ``{bot}``
    placeholder or no name at all.
    """
    from botforge.core.services.i18n import MessageCatalog

    catalog = MessageCatalog("config")
    for locale in ("fr", "en"):
        catalog.section("commands", locale)  # the sections load
        offenders = [
            key
            for key in catalog.section("", locale)
            if "BotForge" in str(catalog.render(key, locale))
        ]
        assert not offenders, f"{locale} shows the project name: {offenders}"


def test_no_locale_value_carries_a_literal_escape() -> None:
    """A single-quoted yaml value never decodes unicode escapes (2026-12-22).

    The last-matches empty note rendered a literal escaped accent to the
    players (the monkey test's encoding report): a json-escaped string
    had landed between SINGLE quotes, where yaml keeps every backslash
    verbatim. Double-quoted values decode their escapes; the guard keeps
    every future locale edit honest.
    """
    import re

    for name in ("fr.yaml", "en.yaml"):
        raw = (CONFIG_DIR / "locales" / name).read_text(encoding="utf-8")
        for line in raw.splitlines():
            value = line.split(":", 1)[-1].strip()
            if value.startswith("'") and re.search(r"\\u[0-9a-fA-F]{4}|\\U[0-9a-fA-F]{8}", value):
                raise AssertionError(f"{name} renders literal escapes: {line.strip()}")



def test_the_wired_discord_keys_resolve_in_both_locales() -> None:
    """Every literal i18n key the Discord layer wires must resolve (2026-12-22).

    The monkey test surfaced hardcoded-by-fallback strings: home.py called
    tr with a bare profile.add_button key while it lives under
    replies.profile. - the render silently fell back to the French
    fallback in every locale. The guard extracts the literal keys each
    module wires (each with its own wrapper's prefix) and asserts both
    locales carry them; a misplaced key can never ship again.
    """
    import re

    catalog = MessageCatalog(CONFIG_DIR)
    discord_dir = CONFIG_DIR.parent / "src" / "botforge" / "discord"
    wrappers = {
        "home.py": {"tr": "", "reply": "replies.", "tr_guild": "", "reply_guild": "replies."},
        "console.py": {"tr": "console.", "_tr_guild": "console."},
        "mods_forum.py": {"_tr": "mods.forum."},
        "mod_beta.py": {"tr": ""},
        "admin.py": {"_t": "admin.", "localized": "commands."},
        "scope_pins.py": {"_tr": ""},
        "live_activity.py": {"tr": "", "reply": "replies.", "tr_guild": "", "reply_guild": "replies."},
    }
    for name, plans in wrappers.items():
        path = discord_dir / name
        if not path.exists():
            continue
        source = path.read_text(encoding="utf-8")
        for fn, prefix in plans.items():
            pattern = rf"(?<![\w.]){fn}\((?:[^\n]{{0,160}}?)[\"']([a-z_][a-z0-9_.]*)[\"']"
            for key in sorted(set(re.findall(pattern, source))):
                if len(key) <= 2:
                    continue
                candidates = [prefix + key, key] if prefix else [key]
                for locale in ("fr", "en"):
                    flat = catalog._sections.get(locale, {})
                    assert any(c in flat for c in candidates), (
                        f"{name} wires {fn}({key!r}) which no catalog path resolves ({locale})"
                    )
