

"""The pong mod's exception taxonomy: typed, i18n-ready errors.

`code` is the machine-stable identifier for logs/audits; `user_key`
selects the ephemeral i18n message the cog renders to the player;
`context` carries serializable data only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class ErrorContext:
    """Serializable extra data attached to a PongError (never raised raw)."""

    data: dict[str, Any] = field(default_factory=dict)


class PongError(Exception):
    """Base of the mod's typed errors; subclasses fix `code` and `user_key`."""

    code: str = "PONG_ERROR"
    user_key: str = "pong.errors.unexpected"

    def __init__(self, message: str, context: ErrorContext | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.context = context or ErrorContext()

    def to_dict(self) -> dict[str, Any]:
        """A log/audit-friendly representation."""
        return {"code": self.code, "message": self.message, "context": self.context.data}


class RegistrationError(PongError):
    """Registration failed on the mod's side (storage or validation)."""

    code = "REGISTRATION_ERROR"
    user_key = "pong.errors.registration"


class TableNotFound(PongError):
    """The salon rides no live table (a stale or a foreign channel)."""

    code = "TABLE_NOT_FOUND"
    user_key = "pong.table.not_found"


class NotTablePlayer(PongError):
    """The author is not one of the table's two players (RG-RES-1)."""

    code = "NOT_TABLE_PLAYER"
    user_key = "pong.table.not_player"


class BadScoreFormat(PongError):
    """The score does not fit the X-Y BO format (RG-RES-1)."""

    code = "BAD_SCORE_FORMAT"
    user_key = "pong.table.bad_score"


class NoPendingResult(PongError):
    """No result waits on the table (the validation/contest door)."""

    code = "NO_PENDING_RESULT"
    user_key = "pong.table.no_pending"


class SelfValidation(PongError):
    """The declaring player cannot validate their own result (RG-RES-2)."""

    code = "SELF_VALIDATION"
    user_key = "pong.table.self_validate"


class SelfContest(PongError):
    """The declaring player re-declares instead of contesting (RG-RES-2)."""

    code = "SELF_CONTEST"
    user_key = "pong.table.self_contest"


class ResultContested(PongError):
    """The result is contested; an admin settles it (RG-RES-2)."""

    code = "RESULT_CONTESTED"
    user_key = "pong.table.contested_admin"


class AlreadyValidated(PongError):
    """The table's result is validated; an admin settles any change."""

    code = "RESULT_ALREADY_VALIDATED"
    user_key = "pong.table.already_validated"

class NoLiveTournament(PongError):
    """The action needs a live tournament and none rides the guild."""

    code = "NO_LIVE_TOURNAMENT"
    user_key = "pong.engine.setup_first"


class RoundIncomplete(PongError):
    """The previous round still holds unsettled tables (the M/D door)."""

    code = "ROUND_INCOMPLETE"
    user_key = "pong.engine.round_incomplete"


class PreviewEmpty(PongError):
    """The preview found nobody to pair (the enrollment's own guard)."""

    code = "PREVIEW_EMPTY"
    user_key = "pong.engine.preview_empty"


class StartEmpty(PongError):
    """The freeze found no seat to seed (the registrations hold nobody).

    The owner's 2026-12-23 incident: the freeze birthed a running
    tournament with zero players (the round door then refused every
    opening). The start enrolls the candidates first and refuses
    BEFORE the machine moves - the enrollment stands, the organizer
    waits for the players.
    """

    code = "START_EMPTY"
    user_key = "pong.engine.start_empty"


class RoundAlreadyOpened(PongError):
    """The reopen door met a tournament whose round already stands.

    A round document is the point of no return (the owner's
    2026-12-23 direction): the registrations reopen only while NO
    round ever opened - once one stands the seats, the seeds and the
    salons hold, the organizer arbitrates instead.
    """

    code = "ROUND_ALREADY_OPENED"
    user_key = "pong.engine.reopen_has_rounds"


class NotTestTournament(PongError):
    """The cleanup door met a tournament the tester panel never created.

    The owner's 2026-12-21 incident report: the test cleanup wiped a
    standing PROD tournament whole (the rounds, the seats, the
    applications). The reset now refuses before anything moves - a
    tournament born outside the 🧪 panel is not the tester's to touch.
    """

    code = "NOT_TEST_TOURNAMENT"
    user_key = "pong.engine.reset_not_test"


class RoundClosed(PongError):
    """The round is closed; the players' doors refuse (the admin settles)."""

    code = "ROUND_CLOSED"
    user_key = "pong.table.round_closed"


class NoSchedule(PongError):
    """The table carries no appointment to cancel."""

    code = "NO_SCHEDULE"
    user_key = "pong.table.no_schedule"


class ScheduleSelfConfirm(PongError):
    """The proposer's own proposal is the other player's to sign."""

    code = "SCHEDULE_SELF_CONFIRM"
    user_key = "pong.table.schedule_self_confirm"


class ScheduleAlreadyConfirmed(PongError):
    """The appointment already carries both players' signatures."""

    code = "SCHEDULE_ALREADY_CONFIRMED"
    user_key = "pong.table.schedule_already_confirmed"


class TooManyCasts(PongError):
    """The caster already holds two live casts (the panel's cap)."""

    code = "TOO_MANY_CASTS"
    user_key = "pong.cast.too_many"


class CastNotFound(PongError):
    """The addressed cast record does not ride the guild (stale panel)."""

    code = "CAST_NOT_FOUND"
    user_key = "pong.cast.not_found"


class CastNeedsAppointment(PongError):
    """The cast door refuses a match without a confirmed appointment."""

    code = "CAST_NEEDS_APPOINTMENT"
    user_key = "pong.cast.needs_appointment"


class CastAlreadyCasted(PongError):
    """The caster already covers this event (the record keys on both)."""

    code = "CAST_ALREADY_CASTED"
    user_key = "pong.cast.already"


class CastMatchSettled(PongError):
    """The cast door refuses a match already settled (played/forced)."""

    code = "CAST_MATCH_SETTLED"
    user_key = "pong.cast.match_settled"
