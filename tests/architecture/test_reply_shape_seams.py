"""The reply-shape seams \u2014 the tuple arity agrees across every layer.

The 2026-12-01 lesson (merlin, live): the SyncStats reply grew a
fourth field (histories); the game service's proxy unpacked 4 while
the provider client still returned 3 \u2014 the ValueError only surfaced
IN PRODUCTION, because the seam was typed ``Any`` (mypy blind) and
every unit mock copied the shape of its own side (a fake accepts
anything).

These guards pin the arity of a reply-shape change at EVERY layer of
the chain, and keep the seam TYPED so mypy stays the enforcement: a
future shape change that misses one layer fails HERE, at commit time,
never on the owner's click.
"""

from __future__ import annotations

import ast
from pathlib import Path

import botforge.core.rpc.game_client as game_client
import botforge.ext_librematch.server as ext_server
import botforge.game_aoe2.rpc as game_rpc
from botforge.core.rpc.game_client import GameProviderClient

ROOT = Path(__file__).resolve().parent.parent.parent

# THE reply-shape contract of the gated stats sync (owner 2026-12-01):
# (ok, statuses, error, histories)
SYNC_STATS_SHAPE = "tuple[bool, int, str, int]"


def _find_func(module: object, name: str) -> ast.AsyncFunctionDef:
    """Find one function's AST node inside a module file."""
    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"{getattr(module, '__name__', module)} has no function {name!r}")


def _return_annotation(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Render a function's return annotation (source form)."""
    assert node.returns is not None, f"{node.name} carries no return annotation"
    return ast.unparse(node.returns)


def _tuple_arity(annotation: str) -> int:
    """Count a tuple annotation's elements."""
    inner = annotation[annotation.index("[") + 1 : annotation.rindex("]")]
    return len([part for part in inner.split(",") if part.strip()])


def test_the_sync_stats_reply_agrees_at_every_layer() -> None:
    """The gated sync's tuple shape is ONE shape at every hop.

    The provider handler (ext-librematch), the provider client
    (GameProviderClient) and the consuming proxy all carry the SAME
    arity \u2014 the merlin ValueError ("expected 4, got 3") can never ride
    a half-updated chain again.
    """
    # 1) the ext handler's wire: the inner sync_stats closure
    handler = _find_func(ext_server, "sync_stats")
    assert _return_annotation(handler) == SYNC_STATS_SHAPE, (
        "ext-librematch's sync_stats changed shape - update EVERY layer in "
        "the same commit (the client, the proxy) or the ValueError returns"
    )
    # 2) the provider client's return
    client = _find_func(game_client, "sync_stats")
    assert _return_annotation(client) == SYNC_STATS_SHAPE, (
        "GameProviderClient.sync_stats drifted from the provider's shape - "
        "the proxy unpacks what this returns"
    )
    # 3) the consuming proxy's unpack count
    servicer = _find_func(game_rpc, "SyncStats")
    unpacks = [
        node
        for node in ast.walk(servicer)
        if isinstance(node, ast.Assign)
        and isinstance(node.targets[0], (ast.Tuple, ast.List))
        and len(node.targets[0].elts) == 4
    ]
    assert unpacks, "the game service's SyncStats proxy unpacks the 4-tuple"


def test_the_stats_provider_seam_stays_typed() -> None:
    """The provider seam is TYPED, never ``Any``.

    The merlin bug walked past mypy because ``stats_provider`` rode an
    ``Any`` annotation: the proxy's unpack and the client's return
    were two shapes mypy could never compare. The annotation IS the
    enforcement \u2014 reverting it to Any reopens the hole.
    """
    init = _find_func(game_rpc, "__init__")
    for arg in init.args.args:
        if arg.arg == "stats_provider":
            assert arg.annotation is not None, "stats_provider carries its type"
            assert ast.unparse(arg.annotation) != "Any", (
                "the provider seam must stay typed - an Any seam is what let "
                "the 3-tuple/4-tuple mismatch reach production"
            )
            return
    raise AssertionError("the servicer's __init__ lost the stats_provider parameter")


def test_the_provider_client_signature_matches_the_servicer_seam() -> None:
    """The wired type IS the client the proxy unpacks.

    The servicer's ``stats_provider`` parameter must be
    ``GameProviderClient``: the static link that makes mypy compare the
    proxy's unpack against the client's real return shape.
    """
    import typing

    hints = typing.get_type_hints(game_rpc.GameDataServicer.__init__)
    assert hints.get("stats_provider") is not None, "the seam is annotated"
    assert GameProviderClient in (
        typing.get_args(hints["stats_provider"]) or (hints["stats_provider"],)
    ), "the seam carries GameProviderClient - mypy compares the shapes"
