"""Unit tests for the bot entry point (botforge-services#12, #34)."""

from __future__ import annotations

import logging

import pytest

from botforge.discord.bot import main as bot_main


def test_ready_log_line_is_stable() -> None:
    """CI smoke tests grep for this exact marker; it must not drift."""
    assert bot_main.READY_LOG_LINE == "BOTFORGE_BOT_READY"


def test_main_exits_nonzero_when_gateway_fails(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A gateway startup failure must be a loud, non-zero exit."""

    async def failing_run_bot() -> None:
        raise RuntimeError("gateway unreachable")

    monkeypatch.setattr(bot_main, "run_bot", failing_run_bot)
    with caplog.at_level(logging.ERROR):
        with pytest.raises(SystemExit) as excinfo:
            bot_main.main()
    assert excinfo.value.code != 0


def test_main_swallows_keyboard_interrupt(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ctrl-C during the event loop is a clean shutdown, not a failure."""

    async def interrupted_run_bot() -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(bot_main, "run_bot", interrupted_run_bot)
    bot_main.main()


def test_preflight_fails_without_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Preflight is fail-closed on missing environment variables."""
    for var in ("MONGO_URI", "REDIS_URI", "DISCORD_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    assert bot_main.preflight() == 1


def test_the_gateway_zombie_guard_exits_the_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The gateway ZOMBIE guard (merlin 2026-12-02): the process lived,
    the healthz answered, the websocket was DEAD - ``connect()`` sat
    awaiting an event that never fired and the bot stayed offline for
    hours with ZERO log lines. When the heartbeat acks stop beyond the
    window, the guard EXITS the process (docker restarts it)."""
    import asyncio

    class _StaleBot:
        """A bot whose last heartbeat ack is older than the window."""

        latency = bot_main.GATEWAY_ZOMBIE_LATENCY_S * 2

    class _FreshBot:
        """A bot whose acks flow - the guard never exits."""

        latency = 0.1

    exits: list[int] = []

    def _fake_exit(code: int) -> None:
        exits.append(code)
        raise SystemExit(code)

    async def _no_sleep(seconds: float) -> None:
        del seconds

    monkeypatch.setattr(bot_main, "GATEWAY_ZOMBIE_POLL_S", 0.01)
    monkeypatch.setattr("os._exit", _fake_exit)

    async def _one_poll(bot: object) -> None:
        task = asyncio.ensure_future(bot_main._guard_the_gateway(bot))
        await asyncio.sleep(0.05)
        task.cancel()

    # a STALE latency: the guard exits the process with its code
    with pytest.raises(SystemExit) as stale:
        asyncio.run(_one_poll(_StaleBot()))
    assert stale.value.code == bot_main.GATEWAY_ZOMBIE_EXIT
    # a FRESH latency: the guard loops on, nobody exits
    asyncio.run(_one_poll(_FreshBot()))
    assert exits == [bot_main.GATEWAY_ZOMBIE_EXIT], "only the stale latency ever exits"


def test_the_home_channel_flag_is_data_driven(monkeypatch: pytest.MonkeyPatch) -> None:
    """home-removal-v1: the 🏛-home salon is never provisioned on this
    deployment (services.yaml discord.home_channel: false) — and the env
    override is the escape hatch."""
    from botforge.discord.bot.factory import _home_channel_enabled

    monkeypatch.delenv("BOTFORGE_HOME_CHANNEL", raising=False)
    assert _home_channel_enabled() is False  # the config ships disabled
    monkeypatch.setenv("BOTFORGE_HOME_CHANNEL", "1")
    assert _home_channel_enabled() is True
    monkeypatch.setenv("BOTFORGE_HOME_CHANNEL", "0")
    assert _home_channel_enabled() is False
