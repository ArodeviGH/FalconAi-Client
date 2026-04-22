"""
Trade Executor — wraps py_clob_client to place limit/market orders on Polymarket.
In dry-run mode it logs the intended trade without touching Polymarket.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


@dataclass
class TradeResult:
    success:   bool
    order_id:  Optional[str]
    size_usdc: float
    side:      str
    market_id: str
    token_id:  Optional[str]
    price:     float
    dry_run:   bool
    error:     Optional[str] = None
    raw:       Optional[Dict[str, Any]] = None


class TradeExecutor:
    def __init__(self, polymarket_cfg, dry_run: bool = True):
        self._dry_run = dry_run
        self._cfg = polymarket_cfg
        self._clob = None
        self._cred_cache: Dict[str, Any] = {}

    def _get_clob(self):
        if self._clob is None:
            from py_clob_client.client import ClobClient
            from py_clob_client.clob_types import ApiCreds

            chain_id = int(getattr(self._cfg, "polymarket__chain_id", None) or 137)
            kw = {
                "host": "https://clob.polymarket.com",
                "key":  self._cfg.polymarket__pk,
                "chain_id": chain_id,
            }
            sig = self._cfg.polymarket__clob_signature_type
            if sig is not None:
                kw["signature_type"] = sig
            funder = (self._cfg.polymarket__clob_funder or "").strip()
            if funder:
                kw["funder"] = funder

            if self._cfg.polymarket__derive_clob_api_creds:
                client = ClobClient(creds=None, **kw)
                cached = self._cred_cache.get("_derived")
                if cached is None:
                    cached = client.create_or_derive_api_creds()
                    self._cred_cache["_derived"] = cached
                client.set_api_creds(cached)
                self._clob = client
            else:
                self._clob = ClobClient(
                    creds=ApiCreds(
                        api_key=self._cfg.polymarket__api_key,
                        api_secret=self._cfg.polymarket__api_secret,
                        api_passphrase=self._cfg.polymarket__api_passphrase,
                    ),
                    **kw,
                )
        return self._clob

    def _resolve_token_id(self, market_id: str, side: str) -> Optional[str]:
        """Look up the YES/NO token ID from the CLOB market data."""
        try:
            clob = self._get_clob()
            market = clob.get_market(market_id)
            tokens = market.get("tokens", []) if isinstance(market, dict) else []
            for tok in tokens:
                if tok.get("outcome", "").upper() == side.upper():
                    return tok.get("token_id")
        except Exception as exc:
            logger.warning("Could not resolve token_id for %s %s: %s", market_id, side, exc)
        return None

    def execute(self, decision) -> TradeResult:
        """
        Place a GTC limit order for the given TradeDecision.
        In dry-run mode no order is submitted.
        """
        if self._dry_run:
            logger.info(
                "[DRY-RUN] Would BUY %s %s @ %.4f  size=$%.2f  market=%s",
                decision.side, decision.market_title or decision.market_id,
                decision.entry_price, decision.size_usdc, decision.market_id[:12],
            )
            return TradeResult(
                success=True, order_id=None,
                size_usdc=decision.size_usdc, side=decision.side,
                market_id=decision.market_id, token_id=None,
                price=decision.entry_price, dry_run=True,
            )

        try:
            clob = self._get_clob()
            token_id = self._resolve_token_id(decision.market_id, decision.side)
            if not token_id:
                return TradeResult(
                    success=False, order_id=None,
                    size_usdc=decision.size_usdc, side=decision.side,
                    market_id=decision.market_id, token_id=None,
                    price=decision.entry_price, dry_run=False,
                    error="Could not resolve token_id",
                )

            # Convert USDC size to contract count at the given price
            contracts = round(decision.size_usdc / max(decision.entry_price, 0.01), 2)

            from py_clob_client.clob_types import OrderArgs, OrderType
            args = OrderArgs(
                token_id=token_id,
                price=decision.entry_price,
                size=contracts,
                side="BUY",
            )
            resp = clob.create_and_post_order(args)
            order_id = resp.get("orderID") or resp.get("order_id") if isinstance(resp, dict) else None

            logger.info(
                "[LIVE] Order placed: %s %s @ %.4f  $%.2f  order_id=%s",
                decision.side, decision.market_id[:12], decision.entry_price,
                decision.size_usdc, order_id,
            )
            return TradeResult(
                success=True, order_id=order_id,
                size_usdc=decision.size_usdc, side=decision.side,
                market_id=decision.market_id, token_id=token_id,
                price=decision.entry_price, dry_run=False, raw=resp,
            )

        except Exception as exc:
            logger.error("Order placement failed for %s: %s", decision.market_id, exc)
            return TradeResult(
                success=False, order_id=None,
                size_usdc=decision.size_usdc, side=decision.side,
                market_id=decision.market_id, token_id=None,
                price=decision.entry_price, dry_run=False, error=str(exc),
            )
