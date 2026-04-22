"""
WebSocket listener — connects to the Falcon AI signal server,
receives signals, filters them through the local risk engine,
and hands approved signals to the trade executor.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Callable, List, Optional

import websockets
from websockets.exceptions import ConnectionClosedError, ConnectionClosedOK

from config import FalconConfig
from dry_run_log import log as log_trade
from risk_filter import RiskFilter, TradeDecision
from trade_executor import TradeExecutor, TradeResult

logger = logging.getLogger(__name__)

RECONNECT_DELAY_INITIAL = 5    # seconds
RECONNECT_DELAY_MAX     = 120
PING_INTERVAL           = 25   # send ping every N seconds


class SignalListener:
    """
    Persistent WebSocket client.  Reconnects automatically with
    exponential back-off on disconnect or error.
    """

    def __init__(
        self,
        cfg: FalconConfig,
        risk_filter: RiskFilter,
        executor: TradeExecutor,
        on_signal: Optional[Callable[[dict], None]] = None,
    ):
        self._cfg        = cfg
        self._risk       = risk_filter
        self._executor   = executor
        self._on_signal  = on_signal  # optional hook for the dashboard
        self._connected  = False
        self._total_received = 0
        self._reconnect_delay = RECONNECT_DELAY_INITIAL

    # ─── Public API ───────────────────────────────────────────────────────────

    async def run_forever(self) -> None:
        while True:
            try:
                await self._connect_and_listen()
                self._reconnect_delay = RECONNECT_DELAY_INITIAL
            except (ConnectionClosedError, ConnectionClosedOK) as exc:
                self._connected = False
                logger.warning("WS disconnected (%s). Reconnecting in %ds…", exc, self._reconnect_delay)
            except Exception as exc:
                self._connected = False
                logger.error("WS error: %s. Reconnecting in %ds…", exc, self._reconnect_delay)

            await asyncio.sleep(self._reconnect_delay)
            self._reconnect_delay = min(self._reconnect_delay * 2, RECONNECT_DELAY_MAX)

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def total_signals_received(self) -> int:
        return self._total_received

    # ─── Connection loop ──────────────────────────────────────────────────────

    async def _connect_and_listen(self) -> None:
        url = f"{self._cfg.falcon_ws_url}?apiKey={self._cfg.falcon_api_key}"
        logger.info("Connecting to signal server: %s", self._cfg.falcon_ws_url)

        async with websockets.connect(
            url,
            ping_interval=PING_INTERVAL,
            ping_timeout=20,
        ) as ws:
            self._connected = True
            logger.info("Connected to Falcon AI signal server")

            # Subscribe to configured categories
            await ws.send(json.dumps({
                "type": "subscribe",
                "categories": self._cfg.categories,
            }))

            async for raw in ws:
                await self._handle_message(raw)

    async def _handle_message(self, raw: str) -> None:
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            return

        msg_type = msg.get("type")

        if msg_type == "connected":
            logger.info("Server: %s", msg.get("message", ""))

        elif msg_type == "subscribed":
            cats = msg.get("categories", [])
            label = ", ".join(cats) if cats else "ALL"
            logger.info("Subscribed to categories: [%s]", label)

        elif msg_type == "signal":
            self._total_received += 1
            await self._process_signal(msg)

        elif msg_type == "pong":
            pass  # heartbeat reply

        else:
            logger.debug("Unknown message type: %s", msg_type)

    async def _process_signal(self, signal: dict) -> None:
        sid = signal.get("id", "?")
        logger.info(
            "Signal received: %s  [%s/%s]  %s @ %.4f  edge=%.4f  conf=%.4f  server_kelly=%.2f%%",
            sid, signal.get("category"), signal.get("signal_type"),
            signal.get("side"), signal.get("entry_price", 0),
            signal.get("edge", 0), signal.get("confidence", 0),
            signal.get("suggested_size_pct", 0),
        )

        # Notify dashboard hook (non-blocking)
        if self._on_signal:
            try:
                self._on_signal(signal)
            except Exception:
                pass

        # Local risk filter
        decision: TradeDecision = self._risk.evaluate(signal)

        if not decision.execute:
            log_trade(decision)
            return

        # Execute (live or dry-run)
        result: TradeResult = self._executor.execute(decision)

        if result.success:
            self._risk.record_trade_opened(decision.size_usdc)

        log_trade(decision, result)
