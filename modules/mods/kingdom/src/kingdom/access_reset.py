"""Platform-agnostic contracts for temporary Discord access resets.

The Discord adapter lives in the cog layer. This module only carries the
report shape shared by the per-player admin action and the season close,
so both surfaces render and log the same data without owning Discord
objects or persistence details.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class AccessResetReport:
    """The outcome of one idempotent temporary-access reset."""

    scope: str
    member_count: int = 0
    role_removals: dict[str, int] = field(default_factory=dict)
    overwrite_clears: int = 0
    channel_deletions: int = 0
    role_deletions: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """Whether the reset completed without a failed Discord write."""
        return not self.errors

    @property
    def removed_role_count(self) -> int:
        """Return the total number of removed role assignments."""
        return sum(self.role_removals.values())

    def record_roles(self, key: str, count: int = 1) -> None:
        """Add successful role removals under a stable logical key."""
        if count <= 0:
            return
        self.role_removals[str(key)] = self.role_removals.get(str(key), 0) + int(count)

    def record_error(self, category: str, target: str, error: BaseException | str) -> None:
        """Record one failed element without stopping the other elements."""
        message = str(error).strip() or error.__class__.__name__
        self.errors.append(f"{category}:{target}: {message}"[:500])

    def record_warning(self, category: str, target: str, message: str) -> None:
        """Record a degraded element that did not fail the reset."""
        self.warnings.append(f"{category}:{target}: {message}"[:500])

    def merge(self, other: AccessResetReport) -> None:
        """Fold another report into this one (shared seam composition)."""
        self.member_count += other.member_count
        for key, count in other.role_removals.items():
            self.record_roles(key, count)
        self.overwrite_clears += other.overwrite_clears
        self.channel_deletions += other.channel_deletions
        self.role_deletions += other.role_deletions
        self.errors.extend(other.errors)
        self.warnings.extend(other.warnings)

    def to_dict(self) -> dict[str, Any]:
        """Return the log-friendly data form of the report."""
        return {
            "scope": self.scope,
            "members": self.member_count,
            "roles": dict(sorted(self.role_removals.items())),
            "role_assignments_removed": self.removed_role_count,
            "overwrites_cleared": self.overwrite_clears,
            "channels_deleted": self.channel_deletions,
            "roles_deleted": self.role_deletions,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "ok": self.ok,
        }


__all__ = ["AccessResetReport"]
