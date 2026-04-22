"""
Local risk filter — applies user's bankroll, position caps and preset multipliers
to each incoming signal before forwarding to the trade executor.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Dict, Optional

from config import FalconConfig

logger = logging.getLogger(__name__)


@dataclass
class TradeDecision:
    """Outcome of the local risk filter for a given signal."""
    execute:      bool
    size_usdc:    float
    reason:       str
    signal_id:    str
    market_id:    str
    market_title: str
    side:         str
    entry_price:  float
    edge:         float
    confidence:   float
    category:     str
    suggested_by_server: float  # server Kelly suggestion (%)
    applied_size_pct:    float  # what we actually use


class RiskFilter:
    """
    Stateful filter: tracks daily spend and open positions to enforce circuit-breakers.
    Thread-safe enough for single-threaded asyncio loop usage.
    """

    def __init__(self, cfg: FalconConfig):
        self._cfg = cfg
        self._daily_spend: Dict[date, float] = {}
        self._open_positions: int = 0

    # ─── Main entry point ─────────────────────────────────────────────────────

    def evaluate(self, signal: dict) -> TradeDecision:
        """Return a TradeDecision for the given signal dict."""
        today = datetime.utcnow().date()
        daily_spend = self._daily_spend.get(today, 0.0)

        allow_types = self._cfg.allowed_signal_types
        if allow_types:
            st = str(signal.get("signal_type") or "").strip()
            if st not in allow_types:
                return self._reject(
                    signal,
                    f"Signal type '{st or '(missing)'}' not in SIGNAL_TYPES allowlist",
                )

        if self._cfg.signal_min_edge > 0:
            edge = float(signal.get("edge") or 0)
            if edge < self._cfg.signal_min_edge:
                return self._reject(
                    signal,
                    f"Edge {edge:.4f} below SIGNAL_MIN_EDGE {self._cfg.signal_min_edge}",
                )

        if self._cfg.signal_min_confidence > 0:
            conf = float(signal.get("confidence") or 0)
            if conf < self._cfg.signal_min_confidence:
                return self._reject(
                    signal,
                    f"Confidence {conf:.4f} below SIGNAL_MIN_CONFIDENCE {self._cfg.signal_min_confidence}",
                )

        # Expired signals
        expires_at = signal.get("expires_at")
        if expires_at:
            try:
                exp = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
                if exp < datetime.now(exp.tzinfo):
                    return self._reject(signal, "Signal expired")
            except ValueError:
                pass

        # Position count
        if self._open_positions >= self._cfg.trading__max_open_positions:
            return self._reject(signal, f"Max open positions reached ({self._open_positions})")

        # Daily spend
        if daily_spend >= self._cfg.trading__max_daily_spend_usdc:
            return self._reject(signal, f"Daily spend limit reached (${daily_spend:.2f})")

        # Size calculation
        server_pct = signal.get("suggested_size_pct", 0.0)
        local_pct  = server_pct * self._cfg.kelly_multiplier

        # Cap to preset's max bankroll % and absolute position limit
        max_pct = self._cfg.max_bankroll_pct * 100  # convert to %
        applied_pct = min(local_pct, max_pct)
        size_usdc = (applied_pct / 100) * self._cfg.trading__bankroll_usdc
        size_usdc = min(size_usdc, self._cfg.trading__max_position_usdc)
        size_usdc = min(size_usdc, self._cfg.trading__max_daily_spend_usdc - daily_spend)
        size_usdc = round(size_usdc, 2)

        if size_usdc < 1.0:
            return self._reject(signal, f"Computed size too small (${size_usdc:.2f})")

        logger.info(
            "RiskFilter APPROVE signal=%s %s %s $%.2f "
            "(server_pct=%.2f%%, applied_pct=%.2f%%, bankroll=$%.0f)",
            signal.get("id", "?"), signal.get("side"), signal.get("market_id", "?")[:12],
            size_usdc, server_pct, applied_pct, self._cfg.trading__bankroll_usdc
        )

        return TradeDecision(
            execute=True,
            size_usdc=size_usdc,
            reason="approved",
            signal_id=signal.get("id", ""),
            market_id=signal.get("market_id", ""),
            market_title=signal.get("market_title", ""),
            side=signal.get("side", ""),
            entry_price=signal.get("entry_price", 0),
            edge=signal.get("edge", 0),
            confidence=signal.get("confidence", 0),
            category=signal.get("category", ""),
            suggested_by_server=server_pct,
            applied_size_pct=applied_pct,
        )

    def record_trade_opened(self, size_usdc: float) -> None:
        today = datetime.utcnow().date()
        self._daily_spend[today] = self._daily_spend.get(today, 0.0) + size_usdc
        self._open_positions += 1

    def record_trade_closed(self) -> None:
        self._open_positions = max(0, self._open_positions - 1)

    @property
    def daily_spend_today(self) -> float:
        return self._daily_spend.get(datetime.utcnow().date(), 0.0)

    # ─── Private ──────────────────────────────────────────────────────────────

    def _reject(self, signal: dict, reason: str) -> TradeDecision:
        logger.debug("RiskFilter REJECT signal=%s reason=%s", signal.get("id", "?"), reason)
        return TradeDecision(
            execute=False, size_usdc=0.0, reason=reason,
            signal_id=signal.get("id", ""),
            market_id=signal.get("market_id", ""),
            market_title=signal.get("market_title", ""),
            side=signal.get("side", ""),
            entry_price=signal.get("entry_price", 0),
            edge=signal.get("edge", 0),
            confidence=signal.get("confidence", 0),
            category=signal.get("category", ""),
            suggested_by_server=signal.get("suggested_size_pct", 0),
            applied_size_pct=0.0,
        )
