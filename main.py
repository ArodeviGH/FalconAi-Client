#!/usr/bin/env python3
"""
Falcon AI Client — entry point.

Usage:
    python main.py

The client will:
  1. Load config from .env
  2. Start the local dashboard at http://localhost:8080
  3. Connect to the Falcon AI WebSocket signal server
  4. Filter signals through local risk rules
  5. Execute trades (or log dry-run trades)
  6. Optionally send weekly anonymised stats back to the platform
"""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
from pathlib import Path

import colorlog

# ─── Logging setup ────────────────────────────────────────────────────────────

def _setup_logging(level: str = "INFO") -> None:
    handler = colorlog.StreamHandler()
    handler.setFormatter(colorlog.ColoredFormatter(
        "%(log_color)s%(asctime)s %(levelname)-8s%(reset)s %(name)s — %(message)s",
        datefmt="%H:%M:%S",
        log_colors={"DEBUG": "cyan", "INFO": "green", "WARNING": "yellow", "ERROR": "red", "CRITICAL": "bold_red"},
    ))
    file_handler = logging.FileHandler(Path(__file__).parent / "logs" / "falcon_client.log", encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-8s %(name)s — %(message)s"))
    Path(__file__).parent.joinpath("logs").mkdir(exist_ok=True)

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    root.addHandler(handler)
    root.addHandler(file_handler)


# ─── Main ─────────────────────────────────────────────────────────────────────

async def main() -> None:
    from config import get_config
    from risk_filter import RiskFilter
    from trade_executor import TradeExecutor
    from ws_listener import SignalListener
    import web_ui.server as dashboard

    cfg = get_config()
    _setup_logging(cfg.log_level)
    log = logging.getLogger("falcon")

    from version import __version__

    mode = "DRY-RUN" if cfg.dry_run else "LIVE"
    log.info("=" * 60)
    log.info("Falcon AI Agent v%s starting  [%s mode]", __version__, mode)
    log.info("Risk level : %s  (kelly_multiplier=%.2f, max_bankroll=%.1f%%)",
             cfg.risk_level, cfg.kelly_multiplier, cfg.max_bankroll_pct * 100)
    log.info("Categories : %s", ", ".join(cfg.categories) or "ALL")
    log.info(
        "Signal types: %s",
        ", ".join(cfg.allowed_signal_types) if cfg.allowed_signal_types else "ALL",
    )
    if cfg.signal_min_edge > 0:
        log.info("Min edge     : %.4f (client gate)", cfg.signal_min_edge)
    if cfg.signal_min_confidence > 0:
        log.info("Min confidence: %.4f (client gate)", cfg.signal_min_confidence)
    log.info("Bankroll   : $%.2f  |  Max trade: $%.2f  |  Daily cap: $%.2f",
             cfg.trading__bankroll_usdc, cfg.trading__max_position_usdc, cfg.trading__max_daily_spend_usdc)
    log.info("=" * 60)

    if not cfg.dry_run:
        log.warning("⚠️  LIVE MODE — real USDC will be spent on Polymarket!")

    risk     = RiskFilter(cfg)
    executor = TradeExecutor(cfg, dry_run=cfg.dry_run)

    # Start local dashboard
    dashboard.start(cfg.dashboard_port)

    # Create listener
    listener = SignalListener(
        cfg=cfg,
        risk_filter=risk,
        executor=executor,
        on_signal=dashboard.push_signal,
    )
    dashboard.set_listener(listener)

    # Graceful shutdown
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, lambda: asyncio.create_task(_shutdown(listener, log)))
        except NotImplementedError:
            pass  # Windows

    log.info("Dashboard → http://localhost:%d", cfg.dashboard_port)
    log.info("Press Ctrl+C to stop.")

    await listener.run_forever()


async def _shutdown(listener, log) -> None:
    from report_sender import send_report
    log.info("Shutdown requested — sending final report…")
    await send_report(7)
    log.info("Goodbye.")
    sys.exit(0)


if __name__ == "__main__":
    asyncio.run(main())
