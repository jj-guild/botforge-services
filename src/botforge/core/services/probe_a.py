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

import logging
from typing import Any, Protocol

from botforge.core.ids import roster_entry_id, tournament_id, tournament_scope

logger = logging.getLogger("botforge.core.tournaments")

# The lifecycle states a tournament document may hold; every move
# between them rides TRANSITIONS below (never a direct write).
TOURNAMENT_STATE_DRAFT = "draft"
TOURNAMENT_STATE_OPEN = "open"
TOURNAMENT_STATE_ENROLLING = "enrolling"
TOURNAMENT_STATE_RUNNING = "running"
TOURNAMENT_STATE_CLOSING = "closing"
TOURNAMENT_STATE_CLOSED = "closed"
TOURNAMENT_STATE_PURGED = "purged"

ROSTER_STATE_CANDIDATE = "candidate"
ROSTER_STATE_ENROLLED = "enrolled"
ROSTER_STATE_WAITLIST = "waitlist"
ROSTER_STATE_REPLACING = "replacing"
ROSTER_STATE_DEPARTED = "departed"

#: The one-way machine: (action → (from-state, to-state)). Actions
#: outside this map do not exist; a move whose from-state does not
#: match the document is a bug, never an admin's "oops".
TRANSITIONS: dict[str, tuple[str, str]] = {
    "publish": (TOURNAMENT_STATE_DRAFT, TOURNAMENT_STATE_OPEN),
    "open_enrollment": (TOURNAMENT_STATE_OPEN, TOURNAMENT_STATE_ENROLLING),
    "start": (TOURNAMENT_STATE_ENROLLING, TOURNAMENT_STATE_RUNNING),
    "close": (TOURNAMENT_STATE_RUNNING, TOURNAMENT_STATE_CLOSING),
    "finalize": (TOURNAMENT_STATE_CLOSING, TOURNAMENT_STATE_CLOSED),
    "purge": (TOURNAMENT_STATE_CLOSED, TOURNAMENT_STATE_PURGED),
}

#: The timestamp field each transition stamps on the document.
_TRANSITION_AT: dict[str, str] = {
    "publish": "published_at",
    "open_enrollment": "enrollment_opened_at",
    "start": "started_at",
    "close": "closing_at",
    "finalize": "finalized_at",
    "purge": "purged_at",
}

#: The roster moves (part A wires candidate/enrolled/waitlist/departed;
#: ``replacing`` rides part D — the waitlist backfill of a departure).
_ROSTER_MOVES: dict[str, tuple[str, ...]] = {
    ROSTER_STATE_ENROLLED: (ROSTER_STATE_CANDIDATE, ROSTER_STATE_WAITLIST),
    ROSTER_STATE_WAITLIST: (ROSTER_STATE_CANDIDATE,),
    ROSTER_STATE_DEPARTED: (ROSTER_STATE_ENROLLED, ROSTER_STATE_CANDIDATE),
}
