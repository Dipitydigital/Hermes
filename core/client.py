"""
Polymarket API client — wraps py-clob-client with market discovery via Gamma API.
Handles authentication, market fetching, order placement, and WebSocket connections.
"""

import asyncio
import json
import logging
from typing import Optional
import httpx
import websockets
from datetime import datetime

from core.market import (
    Market, MarketStatus, OrderBook, OrderBookLevel, Side
)

logger = logging.getLogger("hermes.client")


class PolymarketClient:
    """
    High-level Polymarket client combining CLOB + Gamma APIs.

    Usage:
        client = PolymarketClient(settings)
        await client.connect()
        markets = await client.get_active_markets()
        await client.place_order(token_id, side, price, size)
    """

    def __init__(self, settings):
        self.settings = settings
        self._clob_client = None
        self._http = httpx.AsyncClient(timeout=30.0)
        self._ws = None
        self._ws_callbacks: dict[str, list] = {}
        self._authenticated = False

    async def connect(self):
        """Initialize the CLOB client with credentials."""
        try:
            from py_clob_client.client import ClobClient

            sig_type = 1 if self.settings.poly_funder_address else 0
            self._clob_client = ClobClient(
                self.settings.poly_clob_url,
                key=self.settings.poly_private_key,
                chain_id=self.settings.poly_chain_id,
                signature_type=sig_type,
                funder=self.settings.poly_funder_address or None,
            )
            # Derive or create API credentials
            self._clob_client.set_api_creds(
                self._clob_client.create_or_derive_api_creds()
            )
            self._authenticated = True
            logger.info("Connected to Polymarket CLOB API")
        except ImportError:
            logger.warning(
                "py-clob-client not installed — running in data-only mode"
            )
        except Exception as e:
            logger.error(f"Failed to connect to CLOB: {e}")
            raise

    # ── Market Discovery (Gamma API) ─────────────────────────────────────────

    async def get_active_markets(
        self,
        limit: int = 100,
        category: str = "",
        active_only: bool = True,
    ) -> list[Market]:
        """Fetch active markets from the Gamma API."""
        params = {"limit": limit, "active": active_only}
        if category:
            params["tag"] = category

        try:
            resp = await self._http.get(
                f"{self.settings.poly_gamma_url}/markets", params=params
            )
            resp.raise_for_status()
            data = resp.json()

            markets = []
            for m in data:
                try:
                    tokens = m.get("tokens", [])
                    yes_token = next((t for t in tokens if t.get("outcome") == "Yes"), {})
                    no_token = next((t for t in tokens if t.get("outcome") == "No"), {})

                    market = Market(
                        condition_id=m.get("conditionId", m.get("condition_id", "")),
                        question=m.get("question", ""),
                        slug=m.get("slug", ""),
                        description=m.get("description", ""),
                        category=m.get("groupItemTitle", ""),
                        yes_token_id=yes_token.get("token_id", ""),
                        no_token_id=no_token.get("token_id", ""),
                        yes_price=float(yes_token.get("price", 0.5)),
                        no_price=float(no_token.get("price", 0.5)),
                        volume=float(m.get("volume", 0)),
                        liquidity=float(m.get("liquidity", 0)),
                        neg_risk=m.get("negRisk", False),
                        tags=m.get("tags", []),
                    )
                    if m.get("endDate"):
                        market.end_date = datetime.fromisoformat(
                            m["endDate"].replace("Z", "+00:00")
                        )
                    markets.append(market)
                except Exception as e:
                    logger.debug(f"Skipping malformed market: {e}")
                    continue

            logger.info(f"Fetched {len(markets)} active markets")
            return markets
        except Exception as e:
            logger.error(f"Failed to fetch markets: {e}")
            return []

    async def get_market_by_slug(self, slug: str) -> Optional[Market]:
        """Fetch a specific market by its slug."""
        try:
            resp = await self._http.get(
                f"{self.settings.poly_gamma_url}/markets",
                params={"slug": slug},
            )
            resp.raise_for_status()
            data = resp.json()
            if data:
                return (await self.get_active_markets(limit=1))[0] if data else None
        except Exception:
            return None

    async def search_markets(self, query: str, limit: int = 20) -> list[Market]:
        """Search markets by keyword."""
        try:
            resp = await self._http.get(
                f"{self.settings.poly_gamma_url}/markets",
                params={"_q": query, "limit": limit, "active": True},
            )
            resp.raise_for_status()
            # Parse same as get_active_markets
            return await self._parse_gamma_markets(resp.json())
        except Exception as e:
            logger.error(f"Market search failed: {e}")
            return []

    async def _parse_gamma_markets(self, data: list[dict]) -> list[Market]:
        """Parse raw Gamma API response into Market models."""
        markets = []
        for m in data:
            try:
                tokens = m.get("tokens", [])
                yes_token = next((t for t in tokens if t.get("outcome") == "Yes"), {})
                no_token = next((t for t in tokens if t.get("outcome") == "No"), {})
                markets.append(Market(
                    condition_id=m.get("conditionId", ""),
                    question=m.get("question", ""),
                    slug=m.get("slug", ""),
                    yes_token_id=yes_token.get("token_id", ""),
                    no_token_id=no_token.get("token_id", ""),
                    yes_price=float(yes_token.get("price", 0.5)),
                    no_price=float(no_token.get("price", 0.5)),
                    volume=float(m.get("volume", 0)),
                    liquidity=float(m.get("liquidity", 0)),
                    neg_risk=m.get("negRisk", False),
                ))
            except Exception:
                continue
        return markets

    # ── Orderbook (CLOB API) ─────────────────────────────────────────────────

    async def get_orderbook(self, token_id: str) -> OrderBook:
        """Get the current orderbook for a token."""
        if not self._clob_client:
            return OrderBook(token_id=token_id)

        try:
            book = self._clob_client.get_order_book(token_id)
            bids = [OrderBookLevel(price=float(b["price"]), size=float(b["size"]))
                    for b in book.get("bids", [])]
            asks = [OrderBookLevel(price=float(a["price"]), size=float(a["size"]))
                    for a in book.get("asks", [])]
            return OrderBook(token_id=token_id, bids=bids, asks=asks)
        except Exception as e:
            logger.error(f"Failed to get orderbook: {e}")
            return OrderBook(token_id=token_id)

    async def get_midpoint(self, token_id: str) -> Optional[float]:
        """Get the midpoint price for a token."""
        if not self._clob_client:
            return None
        try:
            return float(self._clob_client.get_midpoint(token_id))
        except Exception:
            return None

    async def get_price(self, token_id: str, side: str = "BUY") -> Optional[float]:
        """Get the best available price for a side."""
        if not self._clob_client:
            return None
        try:
            return float(self._clob_client.get_price(token_id, side=side))
        except Exception:
            return None

    # ── Order Execution ──────────────────────────────────────────────────────

    async def place_order(
        self,
        token_id: str,
        side: Side,
        price: float,
        size: float,
        tick_size: str = "0.01",
        neg_risk: bool = False,
    ) -> dict:
        """
        Place a limit order on the CLOB.
        Returns order response dict with 'orderID' on success.
        """
        if not self._clob_client or not self._authenticated:
            raise RuntimeError("Not authenticated — cannot place orders")

        try:
            from py_clob_client.clob_types import OrderArgs
            from py_clob_client.client import Side as ClobSide

            clob_side = ClobSide.BUY if side == Side.BUY else ClobSide.SELL

            order = await asyncio.to_thread(
                self._clob_client.create_and_post_order,
                OrderArgs(
                    token_id=token_id,
                    price=price,
                    size=size,
                    side=clob_side,
                ),
                {
                    "tickSize": tick_size,
                    "negRisk": neg_risk,
                },
            )
            logger.info(
                f"Order placed: {side.value} {size} @ {price} "
                f"(token: {token_id[:12]}...)"
            )
            return order
        except Exception as e:
            logger.error(f"Order failed: {e}")
            return {"error": str(e)}

    async def cancel_order(self, order_id: str) -> bool:
        """Cancel a specific order."""
        if not self._clob_client:
            return False
        try:
            await asyncio.to_thread(self._clob_client.cancel, order_id)
            logger.info(f"Cancelled order {order_id}")
            return True
        except Exception as e:
            logger.error(f"Cancel failed: {e}")
            return False

    async def cancel_all_orders(self) -> bool:
        """Cancel all open orders."""
        if not self._clob_client:
            return False
        try:
            await asyncio.to_thread(self._clob_client.cancel_all)
            logger.info("Cancelled all orders")
            return True
        except Exception as e:
            logger.error(f"Cancel all failed: {e}")
            return False

    async def get_open_orders(self) -> list[dict]:
        """Get all open orders."""
        if not self._clob_client:
            return []
        try:
            return await asyncio.to_thread(self._clob_client.get_orders)
        except Exception as e:
            logger.error(f"Failed to get open orders: {e}")
            return []

    # ── WebSocket (Real-Time Data) ───────────────────────────────────────────

    async def subscribe_market(self, token_ids: list[str], callback):
        """Subscribe to real-time market data via WebSocket."""
        uri = self.settings.poly_ws_url
        try:
            async with websockets.connect(uri) as ws:
                self._ws = ws
                # Subscribe to each token
                for tid in token_ids:
                    sub_msg = json.dumps({
                        "type": "subscribe",
                        "channel": "market",
                        "assets_id": tid,
                    })
                    await ws.send(sub_msg)

                logger.info(f"Subscribed to {len(token_ids)} market feeds")

                async for message in ws:
                    try:
                        data = json.loads(message)
                        await callback(data)
                    except json.JSONDecodeError:
                        continue
        except Exception as e:
            logger.error(f"WebSocket error: {e}")
            self._ws = None

    # ── Cleanup ──────────────────────────────────────────────────────────────

    async def disconnect(self):
        """Clean up connections."""
        if self._ws:
            await self._ws.close()
        await self._http.aclose()
        logger.info("Disconnected from Polymarket")
