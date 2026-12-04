"""Tournament registry: the tournament-first core, part A (D-PONG-038).

Tournaments are first-class entities with a lifecycle of their own:
each instance carries its Discord template (provisioned in part B),
its roster (part C wires the scoped enrollment), its rounds (part D)
and its hall-of-fame summary (part F). The registry is the UNIQUE
WRITER (D-PONG-038): every state move is validated against the
machine below, appended to the document's ``state_history`` and
audited — the wizard and the panels never flip a state by hand.

Machine (one tournament)::

    draft → open → enrolling → running → closing → closed → purged

- ``publish`` (draft → open): the tournament becomes visible; the
  template provisioning rides the transition in part B.
- ``open_enrollment`` (open → enrolling): the scoped enrollment opens
  (D-PONG-042 — the panel pinned in the tournament's registrations
  channel, never a guild-level forum).
- ``start`` (enrolling → running): the roster freezes — every enrolled
  profile is refreshed at the SAME moment (the owner's rule: one
  ranking snapshot for all the players), the hidden tournament ratings
  ratchet (D-PONG-051), and each entry lands its seed (never
  player-facing, D-PONG-027).
- ``close`` (running → closing): the results are in; part F mints the
  hall-of-fame summary on this transition.
- ``finalize`` (closing → closed): the retention countdown starts
  (D-PONG-049 — 14 days, 7 when the guild runs out of headroom).
- ``purge`` (closed → purged): the roster and the rounds drop, the
  tournament document stays as a tombstone (D-PONG-048 — no
  resurrection, a minted summary never pops back).

Storage is namespaced per guild (R8 — one scope, one namespace): the
scope is ``tournament:<guild id>`` and the collections live under it
(``tournaments``, ``roster``, ``rounds``, ``ratings``); the wipe stays
surgical. The registry owns no Discord import (R6/R8): every seam is
a protocol, the platform side wires them.
"""

from __future__ import annotations

from typing import Any

def tournament_seed(rating: dict[str, Any]) -> int:
    """The seeding formula: ``(2 * tournament_elo + tournament_elo_max) // 3``.

    D-PONG-007 generalized (D-PONG-051): the live elo's place is taken
    by the hidden tournament elo, the all-time max by the tournament
    elo's own peak. Seeding stays admin-only — never player-facing
    (D-PONG-027).
    """
    return (2 * int(rating["tournament_elo"]) + int(rating["tournament_elo_max"])) // 3

