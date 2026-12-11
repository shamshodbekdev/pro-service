"""Listener health in Redis, shared by the listener, the API and the bot.

The listener writes a heartbeat every few seconds. Everyone else treats it as *up* only
when the state is ``connected`` and the beat is fresh; otherwise new orders fall back to
receipts (if the admin allowed that).
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from redis.asyncio import Redis

HEALTH = "ps:humo:health"
CONFIG_VERSION = "ps:humo:config"  # bumped on every change the listener must apply
COMMANDS = "ps:humo:cmd"  # list: "restart"
TX_CHANNEL = "ps:humo:tx"  # pub/sub: id of a new transfer for the bot to match
STALE_AFTER = 45.0  # seconds without a heartbeat → down
HEALTH_TTL = 24 * 3600

CONNECTED = "connected"


@dataclass(frozen=True, slots=True)
class Health:
    state: str  # connected | connecting | disconnected | error | not_configured | unknown
    beat: float | None = None
    started: float | None = None
    last_tx: float | None = None
    account: str = ""
    error: str = ""
    cards: int = 0

    def fresh(self, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        return self.beat is not None and now - self.beat < STALE_AFTER

    def up(self, now: float | None = None) -> bool:
        return self.state == CONNECTED and self.fresh(now)

    @property
    def effective_state(self) -> str:
        if self.beat is None:
            return "unknown"
        return self.state if self.fresh() else "down"


def _float(value: str | None) -> float | None:
    try:
        return float(value) if value else None
    except ValueError:
        return None


class HealthBoard:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def read(self) -> Health:
        raw = await self._redis.hgetall(HEALTH)
        data = {
            (k.decode() if isinstance(k, bytes) else k): (v.decode() if isinstance(v, bytes) else v)
            for k, v in raw.items()
        }
        if not data:
            return Health("unknown")
        return Health(
            state=data.get("state", "unknown"),
            beat=_float(data.get("beat")),
            started=_float(data.get("started")),
            last_tx=_float(data.get("last_tx")),
            account=data.get("account", ""),
            error=data.get("error", ""),
            cards=int(data.get("cards") or 0),
        )

    async def listener_up(self) -> bool:
        return (await self.read()).up()

    async def write(self, **fields: str | float | int) -> None:
        mapping: dict[str, str] = {k: str(v) for k, v in fields.items()}
        mapping.setdefault("beat", str(time.time()))
        await self._redis.hset(HEALTH, mapping=dict(mapping))  # type: ignore[arg-type]
        await self._redis.expire(HEALTH, HEALTH_TTL)

    async def bump_config(self) -> None:
        await self._redis.incr(CONFIG_VERSION)

    async def config_version(self) -> int:
        value = await self._redis.get(CONFIG_VERSION)
        return int(value or 0)

    async def command(self, name: str) -> None:
        await self._redis.rpush(COMMANDS, name)
        await self._redis.expire(COMMANDS, 300)

    async def pop_command(self) -> str | None:
        value = await self._redis.lpop(COMMANDS)
        if value is None:
            return None
        return value.decode() if isinstance(value, bytes) else str(value)

    async def announce_tx(self, tx_id: int) -> None:
        await self._redis.publish(TX_CHANNEL, str(tx_id))
