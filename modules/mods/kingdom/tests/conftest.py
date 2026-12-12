"""The kingdom mod's tests: load the core package through the §7 loader.

The tests import ``botforge.mods.kingdom.*`` — the same name the
runtime uses (the loader registers the core package); no sys.path
tricks, one import name everywhere.
"""

from __future__ import annotations


def pytest_configure() -> None:
    import sys

    from botforge.core.services.mod_entrypoint import load_mod_package
    from botforge.core.services.mod_layout import default_repo_root

    load_mod_package("kingdom", default_repo_root())
    # compatibility alias: the reference branch's tests import the cog
    # modules as ``botforge.mods.kingdom.cogs.kingdom.<module>`` (the
    # pre-section-7 spelling); the section-7 loader registers the SAME
    # package as ``botforge.mods.kingdom.cogs`` - one extra alias keeps
    # every import name working without touching the core loader
    cogs = sys.modules.get("botforge.mods.kingdom.cogs")
    nested = "botforge.mods.kingdom.cogs.kingdom"
    if cogs is not None and nested not in sys.modules:
        sys.modules[nested] = cogs
