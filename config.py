"""
Falcon AI Client — simplified configuration.
Reads from .env (or environment variables) and resolves risk preset overrides.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import List, Literal

from dotenv import load_dotenv
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

load_dotenv(Path(__file__).parent / ".env", override=False)


# ─── Risk presets ─────────────────────────────────────────────────────────────

_RISK_PRESETS = {
    "conservative": {"kelly_multiplier": 0.10, "max_bankroll_pct": 0.02},
    "balanced":     {"kelly_multiplier": 0.25, "max_bankroll_pct": 0.05},
    "aggressive":   {"kelly_multiplier": 0.50, "max_bankroll_pct": 0.10},
}


class FalconConfig(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Platform ──────────────────────────────────────────────────────────────
    falcon_api_key: str = Field(..., description="Falcon AI API key")
    falcon_ws_url:  str = Field("wss://api-test.falconai.bot/ws/signals")
    falcon_api_base: str = Field("https://api-test.falconai.bot/api/polymarket")

    # ── Polymarket wallet ─────────────────────────────────────────────────────
    polymarket__pk: str = Field(..., description="Polygon wallet private key")
    polymarket__clob_signature_type: int = Field(0)
    polymarket__clob_funder: str = Field("")
    polymarket__derive_clob_api_creds: bool = Field(True)
    polymarket__api_key: str = Field("")
    polymarket__api_secret: str = Field("")
    polymarket__api_passphrase: str = Field("")
    polymarket__chain_id: int = Field(137, description="Polygon mainnet; use 80002 for Amoy testnet")

    # ── Signal subscription ───────────────────────────────────────────────────
    signal_categories: str = Field("", description="Comma-separated categories or 'all'")
    # Empty = all types. Examples: whale_copy,user_whale_copy,price_signal
    signal_types: str = Field(
        "",
        description="Comma-separated signal_type values; empty allows every type",
    )
    # Extra gates (0 = disabled). Edge/confidence are 0–1 scale as broadcast by server.
    signal_min_edge: float = Field(0.0, ge=0.0)
    signal_min_confidence: float = Field(0.0, ge=0.0, le=1.0)

    # ── Trading ───────────────────────────────────────────────────────────────
    trading__bankroll_usdc: float = Field(1000.0)
    trading__max_position_usdc: float = Field(50.0)
    trading__max_daily_spend_usdc: float = Field(200.0)
    trading__max_open_positions: int = Field(10)

    # ── Risk ──────────────────────────────────────────────────────────────────
    risk_level: Literal["conservative", "balanced", "aggressive"] = Field("balanced")

    # ── Mode ──────────────────────────────────────────────────────────────────
    dry_run: bool = Field(True)
    report_stats_to_platform: bool = Field(True)

    # ── Dashboard ─────────────────────────────────────────────────────────────
    dashboard_port: int = Field(8080)

    # ── Logging ───────────────────────────────────────────────────────────────
    log_level: str = Field("INFO")

    @field_validator("polymarket__pk", "polymarket__api_key",
                     "polymarket__api_secret", "polymarket__api_passphrase",
                     mode="before")
    @classmethod
    def _strip(cls, v: object) -> object:
        return v.strip() if isinstance(v, str) else v

    @property
    def categories(self) -> List[str]:
        raw = self.signal_categories.strip()
        if not raw or raw.lower() == "all":
            return []
        return [c.strip() for c in raw.split(",") if c.strip()]

    @property
    def allowed_signal_types(self) -> List[str]:
        """Non-empty → only these `signal_type` strings are traded."""
        raw = self.signal_types.strip()
        if not raw:
            return []
        return [t.strip() for t in raw.split(",") if t.strip()]

    @property
    def kelly_multiplier(self) -> float:
        return _RISK_PRESETS[self.risk_level]["kelly_multiplier"]

    @property
    def max_bankroll_pct(self) -> float:
        return _RISK_PRESETS[self.risk_level]["max_bankroll_pct"]


_cfg: FalconConfig | None = None


def get_config() -> FalconConfig:
    global _cfg
    if _cfg is None:
        _cfg = FalconConfig()
    return _cfg
