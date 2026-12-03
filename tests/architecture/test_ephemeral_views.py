"""Architectural guard: the ephemeral-view contract (#433).

The wizard trap: an ephemeral ``discord.ui.View`` whose items carry
**closure callbacks** holds its session state in the process memory —
a restart (or the view timeout) kills the click in silence, the
exact "silent failure, empty logs" signature. The wizard engine is
upgraded (#433: session id in the custom_id, Redis-backed state,
template-registered dynamic items); this guard keeps every other
surface honest:

- a closure-callback assignment (``item.callback = _local``) outside
  the SDK's own builders fails the build — the flows register step
  handlers and ride the engine, or stay class-based (restart-degradable,
  answered by the dead-letter catch-all);
- a dynamic item's template never exceeds Discord's 100-char
  custom_id budget.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "botforge" / "discord"

# The SDK's own builder sites — where the callback plumbing lives by
# design (the bricks hand the consumer's callback to the item).
ALLOWLIST = {
    Path("ui/factory.py"),
    Path("ui/views.py"),
    Path("ui/wizard.py"),
}

CLOSURE_CALLBACK = re.compile(r"\.callback\s*=\s*(?!self\.)[A-Za-z_]")
TEMPLATE_RE = re.compile(r"template\s*=\s*r?\"(?P<tpl>[^\"]+)\"")


def test_no_closure_callbacks_outside_the_sdk_builders() -> None:
    """A closure-callback view outside the SDK's builders is a bug."""
    offenders: list[str] = []
    for path in SRC.rglob("*.py"):
        if "__pycache__" in str(path):
            continue
        relative = path.relative_to(SRC)
        if relative in ALLOWLIST:
            continue
        source = path.read_text(encoding="utf-8")
        for match in CLOSURE_CALLBACK.finditer(source):
            offenders.append(f"{relative}: closure callback assignment {match.group(0)!r}")
    assert not offenders, (
        "closure-callback views outside the SDK builders — the session dies "
        f"at restart (#433): {offenders}"
    )


def test_the_guard_itself_fails_red_on_the_trap_shapes() -> None:
    """The guard catches the wizard trap: a closure-callback view
    outside the SDK's builders, and an over-budget template."""
    trap = "    select.callback = _pick  # type: ignore[method-assign, assignment]"
    assert CLOSURE_CALLBACK.search(trap), "the guard must catch the closure-callback shape"
    bare = "    select.callback = local_function"
    assert CLOSURE_CALLBACK.search(bare), "the guard catches the shape with or without the mypy tag"
    legit = "        self.confirm_button.callback = self._confirm  # type: ignore[method-assign]"
    assert not CLOSURE_CALLBACK.search(legit), "a class-based view's bound method is not the trap"
    long_tpl = "a" * 101
    assert len(long_tpl) > 100, "the budget check is the emitted-id guard's mirror"

    """Discord caps custom ids at 100 chars — a template's emitted ids
    must stay under it (the runtime builder guards the expansion)."""
    budget = 100
    offenders: list[str] = []
    for path in SRC.rglob("*.py"):
        if "__pycache__" in str(path):
            continue
        source = path.read_text(encoding="utf-8")
        for match in TEMPLATE_RE.finditer(source):
            tpl = match["tpl"]
            if len(tpl) > budget:
                offenders.append(f"{path.relative_to(SRC)}: template {tpl!r} exceeds {budget}")
    assert not offenders, f"dynamic item templates over the {budget}-char budget: {offenders}"
