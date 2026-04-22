"""
Sends anonymised dry-run performance stats to the Falcon AI platform
for the community stats dashboard (opt-in via REPORT_STATS_TO_PLATFORM=true).
"""

from __future__ import annotations

import logging

import httpx

from config import get_config
from dry_run_log import compute_period_stats

logger = logging.getLogger(__name__)


async def send_report(period_days: int = 7) -> bool:
    cfg = get_config()
    if not cfg.report_stats_to_platform:
        logger.debug("Report sender disabled (REPORT_STATS_TO_PLATFORM=false)")
        return False

    stats = compute_period_stats(period_days)
    stats["dry_run"] = cfg.dry_run
    stats["risk_level"] = cfg.risk_level

    url = f"{cfg.falcon_api_base.rstrip('/')}/signals/dry-run-report"
    headers = {"Authorization": f"Bearer {cfg.falcon_api_key}"}

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(url, json=stats, headers=headers)
            resp.raise_for_status()
            logger.info("Report sent to platform: %s", resp.json())
            return True
    except Exception as exc:
        logger.warning("Failed to send report to platform: %s", exc)
        return False
