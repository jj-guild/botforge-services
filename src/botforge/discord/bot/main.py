"""Bot entry point: loads config, wires core services, starts the Discord client.

The ``--preflight`` mode exercises the real startup path (environment,
MongoDB, Redis, locale catalogs) without connecting to the Discord gateway,
which requires a valid token. The default mode builds the bot through
``create_bot`` (botforge-services#12) and connects to the gateway, logging
a distinctive ready line that CI smoke tests assert on
(botforge-services#12, botforge-services#34).
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Any

from botforge import __version__

READY_LOG_LINE = "BOTFORGE_BOT_READY"


def _build_logger() -> logging.Logger:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    return logging.getLogger("botforge.bot")


def preflight() -> int:
    """Validate the startup path: environment, dependencies and configs."""
    import pymongo
    import redis
    import yaml

    for var in ("MONGO_URI", "REDIS_URI", "DISCORD_TOKEN"):
        if not os.environ.get(var):
            print(f"PREFLIGHT FAIL: {var} is not set")
            return 1

    try:
        client: pymongo.MongoClient[dict[str, object]] = pymongo.MongoClient(
            os.environ["MONGO_URI"], serverSelectionTimeoutMS=5000
        )
        ping = client.admin.command("ping")
        if ping.get("ok") != 1:
            print(f"PREFLIGHT FAIL: MongoDB ping failed: {ping}")
            return 1
    except Exception as exc:
        print(f"PREFLIGHT FAIL: MongoDB unreachable: {exc}")
        return 1
    print("MongoDB ping OK")

    try:
        r = redis.Redis.from_url(os.environ["REDIS_URI"], socket_connect_timeout=5)
        if r.ping() is not True:
            print("PREFLIGHT FAIL: Redis ping failed")
            return 1
    except Exception as exc:
        print(f"PREFLIGHT FAIL: Redis unreachable: {exc}")
        return 1
    print("Redis ping OK")

    for locale in ("en", "fr"):
        path = f"config/locales/{locale}.yaml"
        try:
            with open(path) as fh:
                catalog = yaml.safe_load(fh)
        except OSError as exc:
            print(f"PREFLIGHT FAIL: cannot read {path}: {exc}")
            return 1
        if not isinstance(catalog, dict) or locale not in catalog:
            print(f"PREFLIGHT FAIL: invalid locale catalog {path}")
            return 1
    print("Locale catalogs OK (en, fr)")

    print(f"PREFLIGHT PASS (botforge {__version__})")
    return 0


# The gateway ZOMBIE guard (merlin 2026-12-02): the process lived,
# the healthz answered, the websocket was DEAD - the bot sat offline
# in Discord for hours with ZERO log lines (``connect()`` awaiting an
# internal event that never fired after a RESUME). When the heartbeat
# acks stop flowing beyond this window, the guard logs a distinctive
# line and EXITS the process: docker's ``restart: unless-stopped``
# brings a fresh boot back (the ``inf`` latency is the "never acked"
# floor, a fresh boot's first minute - the guard waits it out).
GATEWAY_ZOMBIE_EXIT = 75
GATEWAY_ZOMBIE_LATENCY_S = 900.0
GATEWAY_ZOMBIE_POLL_S = 120.0


async def _guard_the_gateway(bot: Any) -> None:
    """Watch the heartbeat acks; exit the process when they stop."""
    import asyncio

    while True:
        await asyncio.sleep(GATEWAY_ZOMBIE_POLL_S)
        latency = float(getattr(bot, "latency", float("inf")))
        if latency >= GATEWAY_ZOMBIE_LATENCY_S:
            logging.getLogger("botforge.bot").error(
                "GATEWAY ZOMBIE: no heartbeat ack for %.0fs - restarting the process",
                latency,
            )
            import os

            os._exit(GATEWAY_ZOMBIE_EXIT)


async def run_bot() -> None:
    """Build the bot through the factory and connect to the gateway.

    The health endpoint (``/healthz`` on port 8000) runs for the whole bot
    lifetime: the container healthcheck (Dockerfile) and the infra
    deployment health gate (botforge-infra#4) rely on it.

    When ``CORE_URI`` is set (ADR-0020 split), the wiring to svc-core is
    asserted at startup and logged: ``CORE_WIRING_OK`` (or a warning when
    svc-core is unreachable — the split is progressive, the bot boots
    standalone while seams migrate).
    """
    import os as _os

    from botforge.discord.bot.factory import BotConfig, create_bot
    from botforge.discord.bot.health import HealthServer

    core_uri = _os.environ.get("CORE_URI", "")
    if core_uri:
        from botforge.core.rpc.status import fetch_core_status

        try:
            core_status = await fetch_core_status(core_uri)
            logging.getLogger("botforge.bot").info(
                "CORE_WIRING_OK uri=%s version=%s", core_uri, core_status.version
            )
        except Exception as exc:
            print(f"CORE_WIRING_FAILED uri={core_uri} error={exc}")

    health = HealthServer()
    await health.start()
    bot = create_bot(BotConfig.from_env())
    try:
        await bot.login(os.environ["DISCORD_TOKEN"])
        # the zombie guard rides the whole connection: a gateway that
        # stops acking heartbeats never hangs the process silently
        import asyncio as _asyncio

        guard = _asyncio.create_task(_guard_the_gateway(bot))
        try:
            await bot.connect()
        finally:
            guard.cancel()
    finally:
        await health.stop()


def main() -> None:
    """Run the BotForge Discord bot."""
    import asyncio

    _build_logger()
    try:
        asyncio.run(run_bot())
    except (KeyboardInterrupt, SystemExit):
        pass
    except Exception:
        logging.getLogger("botforge.bot").exception("BOT STARTUP FAILED")
        sys.exit(1)


if __name__ == "__main__":
    if "--preflight" in sys.argv[1:]:
        sys.exit(preflight())
    main()
