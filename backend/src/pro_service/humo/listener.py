"""The HUMO listener process (``pro-service humo-listener``, unit ``pro-service-humo``).

One small process that only does three things:

* keeps a Telethon session (from the database, decrypted in memory) connected through
  :class:`humo_auto_pay.HumoAutoPay` and stores every incoming transfer it reports;
* writes a heartbeat to Redis (state, account, uptime, last transfer);
* follows configuration changes without a restart: cards are added/removed on the
  running client, an account or bot change reconnects, a Redis ``restart`` command
  reconnects.

Matching transfers to orders happens in the bot process, which also owns notifications.
"""

from __future__ import annotations

import asyncio
import contextlib
import signal
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from pro_service.core.logging import get_logger
from pro_service.humo.accounts import AccountStore, ListenerConfig
from pro_service.humo.health import HealthBoard
from pro_service.services.humo import HumoPayments
from pro_service.services.settings import SettingsService

log = get_logger(__name__)

TICK = 5.0  # seconds between heartbeats and config checks
IDLE_WAIT = 10.0  # not configured: look again this often
RETRY_WAIT = (10.0, 30.0, 60.0, 120.0)  # connection failures back off
DISCONNECTED_LIMIT = 90.0  # Telethon reconnects by itself; past this, start over
CATCH_UP_MAX = timedelta(hours=24)


class HumoClient(Protocol):
    """The part of :class:`humo_auto_pay.HumoAutoPay` the listener uses."""

    @property
    def client(self) -> Any: ...

    def add_card(self, card: Any) -> Any: ...
    def remove_card(self, card: Any) -> None: ...
    async def start(self, callback: Any = None, *, block: bool = True) -> None: ...
    async def stop(self) -> None: ...
    async def process_text(self, text: str | None, message_id: int | None = None) -> Any: ...


HumoFactory = Callable[[ListenerConfig, list[str], str], HumoClient]


def humo_factory(config: ListenerConfig, cards: list[str], bot_username: str) -> HumoClient:
    from humo_auto_pay import HumoAutoPay
    from telethon.sessions import StringSession

    client: HumoClient = HumoAutoPay(
        config.api_id,
        config.api_hash,
        session_name=StringSession(config.session),
        cards=cards,
        bot_username=bot_username,
    )
    return client


@dataclass(frozen=True, slots=True)
class Desired:
    """What the running client should look like; a change of ``identity`` reconnects."""

    config: ListenerConfig | None
    cards: dict[str, str]  # last4 → number
    bot_username: str

    @property
    def identity(self) -> tuple[Any, ...]:
        if self.config is None:
            return (None,)
        return (self.config.account_id, self.config.api_id, self.config.session, self.bot_username)


class HumoListener:
    def __init__(
        self,
        store: AccountStore,
        payments: HumoPayments,
        runtime: SettingsService,
        board: HealthBoard,
        *,
        factory: HumoFactory = humo_factory,
        tick: float = TICK,
    ) -> None:
        self._store = store
        self._payments = payments
        self._runtime = runtime
        self._board = board
        self._factory = factory
        self._tick = tick
        self._stop = asyncio.Event()
        self._account_key = "0"
        self._started = time.time()
        self._failures = 0

    def stop(self) -> None:
        self._stop.set()

    async def desired(self) -> Desired:
        settings = await self._runtime.get(fresh=True)
        config = await self._store.config()
        cards = {c.last4: c.number for c in await self._payments.watched_cards()}
        return Desired(config, cards, settings.humo_bot_username)

    async def _sleep(self, seconds: float) -> bool:
        """Wait, waking early on stop. True if we should stop."""
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._stop.wait(), timeout=seconds)
        return self._stop.is_set()

    # ------------------------------------------------------------------ main loop

    async def run_forever(self) -> None:
        log.info("humo.listener_started")
        while not self._stop.is_set():
            want = await self.desired()
            if want.config is None:
                await self._board.write(state="not_configured", account="", error="", cards=0)
                if await self._wait_change(IDLE_WAIT):
                    break
                continue
            if not want.cards:
                # Without watched cards the library would report transfers to every card.
                await self._board.write(
                    state="error", error="no_cards", account="", cards=0, started=self._started
                )
                if await self._wait_change(IDLE_WAIT):
                    break
                continue
            await self._run_session(want)
        await self._board.write(state="disconnected", error="stopped")
        log.info("humo.listener_stopped")

    async def _wait_change(self, seconds: float) -> bool:
        version = await self._board.config_version()
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if await self._sleep(min(self._tick, 2.0)):
                return True
            if await self._board.config_version() != version:
                return False
            await self._board.write()  # keep the beat fresh while idle
        return False

    async def _run_session(self, want: Desired) -> None:
        assert want.config is not None
        self._account_key = str(want.config.tg_user_id or want.config.account_id)
        humo = self._factory(want.config, list(want.cards.values()), want.bot_username)
        await self._board.write(state="connecting", error="", cards=len(want.cards))
        try:
            await humo.start(self.on_transaction, block=False)
        except Exception as exc:  # SessionError, network, unresolvable bot
            self._failures += 1
            wait = RETRY_WAIT[min(self._failures - 1, len(RETRY_WAIT) - 1)]
            error = type(exc).__name__
            log.warning("humo.connect_failed", error=error, retry_in=wait)
            await self._board.write(state="error", error=error[:64])
            with contextlib.suppress(Exception):
                await humo.stop()
            await self._wait_change(wait)
            return
        self._failures = 0
        session_started = time.time()
        account = await self._account_label()
        await self._board.write(
            state="connected", error="", started=session_started, account=account
        )
        log.info("humo.connected", cards=len(want.cards))
        await self._catch_up(humo)
        try:
            await self._supervise(humo, want)
        finally:
            with contextlib.suppress(Exception):
                await humo.stop()

    async def _account_label(self) -> str:
        info = await self._store.info()
        return info.account_name

    async def _supervise(self, humo: HumoClient, want: Desired) -> None:
        version = await self._board.config_version()
        down_since: float | None = None
        cards = dict(want.cards)
        while not await self._sleep(self._tick):
            command = await self._board.pop_command()
            if command == "restart":
                log.info("humo.restart_requested")
                return
            current = await self._board.config_version()
            if current != version:
                version = current
                new = await self.desired()
                if new.identity != want.identity:
                    log.info("humo.reconfigure")
                    return
                cards = self._apply_cards(humo, cards, new.cards)
                if not cards:
                    return
            connected = bool(humo.client.is_connected())
            if connected:
                down_since = None
                await self._board.write(state="connected", cards=len(cards))
            else:
                down_since = down_since or time.time()
                await self._board.write(state="disconnected", cards=len(cards))
                if time.time() - down_since > DISCONNECTED_LIMIT:
                    log.warning("humo.reconnect")
                    return

    @staticmethod
    def _apply_cards(humo: HumoClient, old: dict[str, str], new: dict[str, str]) -> dict[str, str]:
        for last4 in old.keys() - new.keys():
            with contextlib.suppress(Exception):
                humo.remove_card(old[last4])
        for last4, number in new.items():
            if old.get(last4) != number:
                humo.add_card(number)
        log.info("humo.cards_updated", cards=len(new))
        return dict(new)

    async def _catch_up(self, humo: HumoClient) -> None:
        """Transfers that arrived while we were offline (deduplicated by message id)."""
        last = await self._payments.last_at()
        if last is None:
            return  # first connection: older history is not ours to process
        since = max(last, datetime.now(UTC) - CATCH_UP_MAX)
        try:
            bot = await humo.client.get_entity((await self._runtime.get()).humo_bot_username)
            messages = await humo.client.get_messages(bot, limit=50)
        except Exception as exc:
            log.warning("humo.catch_up_failed", error=type(exc).__name__)
            return
        for message in reversed(list(messages or [])):
            date = getattr(message, "date", None)
            if date is None or date < since - timedelta(minutes=2):
                continue
            text = getattr(message, "raw_text", None) or getattr(message, "message", None)
            await humo.process_text(text, message_id=getattr(message, "id", None))

    # ------------------------------------------------------------------ callback

    async def on_transaction(self, tx: Any) -> None:
        """Called by the library for every incoming transfer on a watched card."""
        try:
            tx_id = await self._payments.store(tx, account_key=self._account_key)
        except Exception:
            log.exception("humo.store_failed")
            raise
        if tx_id is not None:
            await self._board.write(state="connected", last_tx=time.time())


async def run_listener(listener: HumoListener) -> None:
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, listener.stop)
    await listener.run_forever()
