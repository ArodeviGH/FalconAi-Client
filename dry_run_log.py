"""
Dry-run trade logger.
Appends every trade decision (approved or rejected) to a local CSV and
maintains an in-memory list that the web dashboard reads.
Also computes the period stats needed for the community report.
"""

from __future__ import annotations

import csv
import threading
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from risk_filter import TradeDecision
from trade_executor import TradeResult

LOG_PATH = Path(__file__).parent / "logs" / "dry_run_trades.csv"
LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

_COLUMNS = [
    "timestamp", "signal_id", "market_id", "market_title", "category",
    "side", "entry_price", "edge", "confidence",
    "server_suggested_pct", "applied_pct", "size_usdc",
    "executed", "dry_run", "order_id", "result", "reason",
]

_lock = threading.Lock()
_records: List[dict] = []   # in-memory for dashboard


def log(decision: TradeDecision, result: Optional[TradeResult] = None) -> None:
    row = {
        "timestamp":            datetime.now(timezone.utc).isoformat(),
        "signal_id":            decision.signal_id,
        "market_id":            decision.market_id,
        "market_title":         decision.market_title,
        "category":             decision.category,
        "side":                 decision.side,
        "entry_price":          decision.entry_price,
        "edge":                 round(decision.edge, 4),
        "confidence":           round(decision.confidence, 4),
        "server_suggested_pct": round(decision.suggested_by_server, 4),
        "applied_pct":          round(decision.applied_size_pct, 4),
        "size_usdc":            decision.size_usdc,
        "executed":             decision.execute,
        "dry_run":              result.dry_run if result else True,
        "order_id":             result.order_id if result else None,
        "result":               "ok" if (result and result.success) else ("filtered" if not decision.execute else "error"),
        "reason":               decision.reason if not decision.execute else (result.error if result and not result.success else ""),
    }

    with _lock:
        _records.append(row)
        file_exists = LOG_PATH.exists()
        with open(LOG_PATH, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=_COLUMNS)
            if not file_exists:
                writer.writeheader()
            writer.writerow(row)


def get_records(limit: int = 500) -> List[dict]:
    with _lock:
        return list(reversed(_records[-limit:]))


def compute_period_stats(period_days: int = 7) -> dict:
    """Compute aggregate stats for the last N days (for community reporting)."""
    cutoff = datetime.now(timezone.utc).timestamp() - period_days * 86_400
    with _lock:
        recent = [
            r for r in _records
            if datetime.fromisoformat(r["timestamp"]).timestamp() >= cutoff
        ]

    signals_received = len(recent)
    executed = [r for r in recent if r["executed"]]
    filtered = [r for r in recent if not r["executed"]]
    settled  = [r for r in executed if r["result"] in ("ok", "error")]

    # Fake settlement for dry-run: treat edge > 0.05 as "win" (approximation)
    wins   = [r for r in settled if float(r.get("edge", 0)) > 0.05]
    losses = [r for r in settled if float(r.get("edge", 0)) <= 0.05]

    total_staked   = sum(float(r["size_usdc"]) for r in executed)
    # Dry-run PnL estimate: edge * size
    realized_pnl   = sum(float(r.get("edge", 0)) * float(r["size_usdc"]) for r in executed)
    max_dd         = -max((float(r["size_usdc"]) for r in losses), default=0.0)

    win_rate = (len(wins) / max(len(settled), 1)) * 100
    roi_pct  = (realized_pnl / max(total_staked, 0.01)) * 100

    by_cat: dict = defaultdict(lambda: {"trades": 0, "wins": 0, "total_staked": 0, "roi": 0.0})
    for r in executed:
        cat = r.get("category", "unknown")
        by_cat[cat]["trades"] += 1
        if float(r.get("edge", 0)) > 0.05:
            by_cat[cat]["wins"] += 1
        by_cat[cat]["total_staked"] += float(r["size_usdc"])

    for cat, v in by_cat.items():
        v["win_rate"] = round((v["wins"] / max(v["trades"], 1)) * 100, 1)
        del v["wins"]

    return {
        "period_days":       period_days,
        "signals_received":  signals_received,
        "trades_executed":   len(executed),
        "trades_filtered":   len(filtered),
        "settled_count":     len(settled),
        "win_count":         len(wins),
        "loss_count":        len(losses),
        "total_staked_usdc": round(total_staked, 2),
        "realized_pnl_usdc": round(realized_pnl, 2),
        "max_drawdown_usdc": round(max_dd, 2),
        "win_rate_pct":      round(win_rate, 2),
        "roi_pct":           round(roi_pct, 2),
        "by_category":       dict(by_cat),
    }
