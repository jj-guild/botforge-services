import pytest

from botforge.core.services.managed_channel import ManagedChannelService


class _RetirePlatform:
    """The narrow platform seam, retirement-only (creation asserts NEVER)."""

    def __init__(self) -> None:
        self.deleted: list[str] = []

    async def find_channel_by_name(self, guild_id: str, name: str) -> str | None:
        return "55"

    async def create_channel(self, guild_id: str, name: str, reason: str) -> str:
        raise AssertionError("the retirement never creates")

    async def channel_exists(self, guild_id: str, channel_id: str) -> bool:
        return True

    async def apply_policy(self, guild_id: str, channel_id: str) -> None:
        raise AssertionError("the retirement never re-applies the policy")

    async def delete_channel(self, guild_id: str, channel_id: str, reason: str) -> None:
        self.deleted.append(str(channel_id))

    async def send_layout(self, guild_id: str, channel_id: str, layout) -> str:
        raise AssertionError("unused")


class _RetireDB:
    def __init__(self) -> None:
        self.deleted: list[str] = []

    async def find_channel(self, guild_id: str, category: str):
        return None

    async def upsert_channel(self, channel) -> None:
        raise AssertionError("the retirement never persists")

    async def delete_channel(self, guild_id: str, category: str) -> bool:
        self.deleted.append(category)
        return True


@pytest.mark.asyncio
async def test_retire_channel_deletes_the_live_channel_and_its_traces() -> None:
    """machine-room-v2 (Drasah 20/12): the home must NOT EXIST under a
    machine room — the retirement deletes the live channel (found by
    name, never created) and clears the stored document so no later
    resolve resurrects it."""
    platform = _RetirePlatform()
    database = _RetireDB()
    service = ManagedChannelService(
        platform=platform, database=database, category="bot_home", name="home"
    )
    deleted = await service.retire_channel("1")
    assert deleted == "55"
    assert platform.deleted == ["55"]
    assert database.deleted == ["bot_home"]


@pytest.mark.asyncio
async def test_retire_channel_without_a_live_channel_is_a_silent_no_op() -> None:
    """Nothing lives, nothing adopts by name — the retirement clears the
    stale traces and reports None, never raising, never creating."""

    class _EmptyPlatform(_RetirePlatform):
        async def find_channel_by_name(self, guild_id: str, name: str) -> str | None:
            return None

    platform = _EmptyPlatform()
    database = _RetireDB()
    service = ManagedChannelService(
        platform=platform, database=database, category="bot_home", name="home"
    )
    assert await service.retire_channel("1") is None
    assert database.deleted == ["bot_home"]
