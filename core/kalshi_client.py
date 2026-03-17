"""
Kalshi API client — REST API with RSA key authentication.

Kalshi is a CFTC-regulated prediction market platform.
Key differences from Polymarket:
  - Prices in cents (1-99), normalized to decimal internally
  - Contract-based sizing (not dollar-based)
  - RSA private key signing for auth
  - Event → Market → Contract hierarchy
"""

import asyncio
import base64
import hashlib
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import httpx

from core.exchange import Exchange
from core.market import Market, MarketStatus, OrderBook, OrderBookLevel, Side

logger = logging.getLogger("hermes.kalshi")

KALSHI_PROD_URL = "https://api.elections.kalshi.com/trade-api/v2"


class KalshiClient(Exchange):
    """
    Kalshi prediction market client.

    Handles RSA authentication, market discovery, order placement,
    and balance queries against the Kalshi REST API.

    Usage:
        client = KalshiClient(settings)
        await client.connect()
        markets = await client.get_active_markets()
        await client.place_order(ticker, Side.BUY, 0.65, 10.0)
    """

    name = "kalshi"

    def __init__(self, settings):
        self.settings = settings
        self._private_key = None
        self._member_id = ""
        self._authenticated = False

        self._base_url = settings.kalshi_api_url or KALSHI_PROD_URL

        self._http = httpx.AsyncClient(
            base_url=self._base_url,
            timeout=30.0,
        )

    # ── Authentication ─────────────────────────────────────────────────────

    async def connect(self) -> None:
        """Load RSA private key and verify credentials."""
        try:
            self._load_private_key()

            # Verify auth by hitting /exchange/status or /portfolio/balance
            resp = await self._request("GET", "/portfolio/balance")
            if resp.status_code == 200:
                data = resp.json()
                self._member_id = data.get("member_id", "")
                balance = data.get("balance", 0) / 100  # cents → dollars
                self._authenticated = True
                logger.info(
                    f"Connected to Kalshi LIVE | Balance: ${balance:.2f}"
                )
            else:
                logger.error(f"Kalshi auth failed: HTTP {resp.status_code}")
                raise ConnectionError(f"Kalshi auth failed: {resp.text}")

        except FileNotFoundError:
            logger.error(
                "Kalshi private key file not found. "
                "Set KALSHI_PRIVATE_KEY_PATH in .env"
            )
            raise
        except Exception as e:
            logger.error(f"Failed to connect to Kalshi: {e}")
            raise

    def _load_private_key(self):
        """Load RSA private key from PEM file."""
        from cryptography.hazmat.primitives.serialization import load_pem_private_key

        key_path = Path(self.settings.kalshi_private_key_path)
        if not key_path.exists():
            raise FileNotFoundError(f"Kalshi key not found: {key_path}")

        key_data = key_path.read_bytes()
        self._private_key = load_pem_private_key(key_data, password=None)
        logger.debug("Loaded Kalshi RSA private key")

    def _sign_request(self, timestamp_ms: int, method: str, path: str) -> str:
        """
        Sign a request using RSA-PSS (PKCS1v15 + SHA256).
        Kalshi expects: base64(sign(timestamp + method + path))
        """
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding

        message = f"{timestamp_ms}{method}{path}".encode()
        signature = self._private_key.sign(
            message,
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
        return base64.b64encode(signature).decode()

    async def _request(
        self, method: str, path: str, json: dict = None, params: dict = None
    ) -> httpx.Response:
        """Make an authenticated request to Kalshi API."""
        timestamp_ms = int(time.time() * 1000)

        headers = {}
        if self._private_key:
            signature = self._sign_request(timestamp_ms, method.upper(), path)
            headers = {
                "KALSHI-ACCESS-KEY": self.settings.kalshi_api_key,
                "KALSHI-ACCESS-SIGNATURE": signature,
                "KALSHI-ACCESS-TIMESTAMP": str(timestamp_ms),
                "Content-Type": "application/json",
            }

        return await self._http.request(
            method=method,
            url=path,
            headers=headers,
            json=json,
            params=params,
        )

    # ── Market Discovery ───────────────────────────────────────────────────

    async def get_active_markets(
        self, limit: int = 100, category: str = ""
    ) -> list[Market]:
        """Fetch active markets from Kalshi."""
        params = {
            "limit": min(limit, 200),
            "status": "open",
        }
        if category:
            params["series_ticker"] = category

        try:
            resp = await self._request("GET", "/markets", params=params)
            resp.raise_for_status()
            data = resp.json()

            markets = []
            for m in data.get("markets", []):
                try:
                    market = self._parse_market(m)
                    if market:
                        markets.append(market)
                except Exception as e:
                    logger.debug(f"Skipping malformed Kalshi market: {e}")
                    continue

            logger.info(f"Fetched {len(markets)} active Kalshi markets")
            return markets

        except Exception as e:
            logger.error(f"Failed to fetch Kalshi markets: {e}")
            return []

    async def search_markets(self, query: str, limit: int = 20) -> list[Market]:
        """Search Kalshi markets by keyword."""
        try:
            # Kalshi doesn't have a dedicated search endpoint,
            # so we fetch events and filter
            resp = await self._request(
                "GET", "/events",
                params={"status": "open", "limit": min(limit * 2, 200)},
            )
            resp.raise_for_status()
            data = resp.json()

            markets = []
            query_lower = query.lower()
            for event in data.get("events", []):
                for m in event.get("markets", []):
                    title = m.get("title", "").lower()
                    subtitle = m.get("subtitle", "").lower()
                    if query_lower in title or query_lower in subtitle:
                        market = self._parse_market(m)
                        if market:
                            markets.append(market)
                            if len(markets) >= limit:
                                return markets

            return markets

        except Exception as e:
            logger.error(f"Kalshi market search failed: {e}")
            return []

    def _parse_market(self, m: dict) -> Optional[Market]:
        """Parse a Kalshi market API response into our Market model."""
        ticker = m.get("ticker", "")
        if not ticker:
            return None

        # Kalshi prices are in cents (0-100) → normalize to decimal
        yes_price = (m.get("yes_ask", 50) or 50) / 100
        no_price = (m.get("no_ask", 50) or 50) / 100

        # Also check last_price / yes_bid for better price data
        if m.get("last_price"):
            yes_price = m["last_price"] / 100
            no_price = 1.0 - yes_price

        # Determine status
        status_str = m.get("status", "open")
        status_map = {
            "open": MarketStatus.ACTIVE,
            "closed": MarketStatus.CLOSED,
            "settled": MarketStatus.RESOLVED,
        }
        status = status_map.get(status_str, MarketStatus.ACTIVE)

        # Parse end date
        end_date = None
        if m.get("close_time"):
            try:
                end_date = datetime.fromisoformat(
                    m["close_time"].replace("Z", "+00:00")
                )
            except Exception:
                pass

        # Build category from event ticker prefix
        event_ticker = m.get("event_ticker", "")
        category = event_ticker.split("-")[0] if event_ticker else ""

        return Market(
            condition_id=ticker,  # Kalshi uses ticker as market ID
            question=m.get("title", m.get("subtitle", "")),
            slug=ticker,
            description=m.get("subtitle", ""),
            category=category,
            end_date=end_date,
            yes_token_id=f"{ticker}:yes",  # Synthetic token IDs for uniformity
            no_token_id=f"{ticker}:no",
            yes_price=round(yes_price, 4),
            no_price=round(no_price, 4),
            volume=float(m.get("volume", 0)),
            liquidity=float(m.get("open_interest", 0)),
            status=status,
            neg_risk=False,
            tags=[event_ticker] if event_ticker else [],
            platform="kalshi",
        )

    # ── Orderbook ──────────────────────────────────────────────────────────

    async def get_orderbook(self, market_id: str) -> OrderBook:
        """Get the orderbook for a Kalshi market (by ticker)."""
        ticker = market_id.split(":")[0] if ":" in market_id else market_id
        try:
            resp = await self._request("GET", f"/markets/{ticker}/orderbook")
            resp.raise_for_status()
            data = resp.json()

            bids = [
                OrderBookLevel(price=lvl[0] / 100, size=float(lvl[1]))
                for lvl in data.get("yes", [])
            ]
            asks = [
                OrderBookLevel(price=lvl[0] / 100, size=float(lvl[1]))
                for lvl in data.get("no", [])
            ]

            return OrderBook(token_id=market_id, bids=bids, asks=asks)

        except Exception as e:
            logger.error(f"Failed to get Kalshi orderbook: {e}")
            return OrderBook(token_id=market_id)

    async def get_price(self, market_id: str, side: str = "BUY") -> Optional[float]:
        """Get the best available price."""
        ticker = market_id.split(":")[0] if ":" in market_id else market_id
        try:
            resp = await self._request("GET", f"/markets/{ticker}")
            resp.raise_for_status()
            m = resp.json().get("market", {})

            if side.upper() == "BUY":
                return (m.get("yes_ask", 50) or 50) / 100
            else:
                return (m.get("yes_bid", 50) or 50) / 100

        except Exception:
            return None

    # ── Order Execution ────────────────────────────────────────────────────

    async def place_order(
        self,
        market_id: str,
        side: Side,
        price: float,
        size: float,
        **kwargs,
    ) -> dict:
        """
        Place a limit order on Kalshi.

        Args:
            market_id: Ticker (e.g., "PRES-2028-DT") or "TICKER:yes"/"TICKER:no"
            side: BUY or SELL
            price: Decimal price (0.01-0.99) — converted to cents internally
            size: USD amount — converted to contract count internally
        """
        if not self._authenticated:
            raise RuntimeError("Not authenticated — cannot place orders")

        # Parse ticker and outcome from market_id
        if ":" in market_id:
            ticker, outcome = market_id.split(":", 1)
        else:
            ticker = market_id
            outcome = "yes"

        # Convert decimal price to cents
        price_cents = max(1, min(99, int(round(price * 100))))

        # Convert USD size to contract count
        # Each contract costs price_cents, pays 100 cents if correct
        contracts = max(1, int(size / (price_cents / 100)))

        order_payload = {
            "ticker": ticker,
            "action": side.value.lower(),  # "buy" or "sell"
            "side": outcome,  # "yes" or "no"
            "type": "limit",
            "count": contracts,
            "yes_price": price_cents if outcome == "yes" else None,
            "no_price": price_cents if outcome == "no" else None,
        }
        # Remove None values
        order_payload = {k: v for k, v in order_payload.items() if v is not None}

        try:
            resp = await self._request("POST", "/portfolio/orders", json=order_payload)

            if resp.status_code in (200, 201):
                data = resp.json()
                order = data.get("order", {})
                order_id = order.get("order_id", "unknown")
                logger.info(
                    f"Kalshi order placed: {side.value} {contracts}x {outcome.upper()} "
                    f"@ {price_cents}c (ticker: {ticker})"
                )
                return {"orderID": order_id, "order": order}
            else:
                error_msg = resp.text
                logger.error(f"Kalshi order failed: {error_msg}")
                return {"error": error_msg}

        except Exception as e:
            logger.error(f"Kalshi order execution failed: {e}")
            return {"error": str(e)}

    async def cancel_order(self, order_id: str) -> bool:
        """Cancel a specific Kalshi order."""
        try:
            resp = await self._request("DELETE", f"/portfolio/orders/{order_id}")
            if resp.status_code == 200:
                logger.info(f"Cancelled Kalshi order {order_id}")
                return True
            else:
                logger.error(f"Kalshi cancel failed: {resp.text}")
                return False
        except Exception as e:
            logger.error(f"Kalshi cancel failed: {e}")
            return False

    async def cancel_all_orders(self) -> bool:
        """Cancel all open Kalshi orders."""
        try:
            # Kalshi doesn't have a bulk cancel — get open orders first
            resp = await self._request(
                "GET", "/portfolio/orders",
                params={"status": "resting"},
            )
            if resp.status_code != 200:
                return False

            orders = resp.json().get("orders", [])
            for order in orders:
                await self.cancel_order(order["order_id"])

            logger.info(f"Cancelled {len(orders)} Kalshi orders")
            return True

        except Exception as e:
            logger.error(f"Kalshi cancel all failed: {e}")
            return False

    # ── Balance & Positions ────────────────────────────────────────────────

    async def get_balance(self) -> float:
        """Get available Kalshi balance in USD."""
        try:
            resp = await self._request("GET", "/portfolio/balance")
            resp.raise_for_status()
            data = resp.json()
            return data.get("balance", 0) / 100  # cents → dollars
        except Exception as e:
            logger.error(f"Failed to get Kalshi balance: {e}")
            return 0.0

    async def get_positions(self) -> list[dict]:
        """Get open Kalshi positions."""
        try:
            resp = await self._request(
                "GET", "/portfolio/positions",
                params={"settlement_status": "unsettled"},
            )
            resp.raise_for_status()
            data = resp.json()

            positions = []
            for p in data.get("market_positions", []):
                positions.append({
                    "market_id": p.get("ticker", ""),
                    "side": "YES" if p.get("position", 0) > 0 else "NO",
                    "size": abs(p.get("position", 0)),
                    "avg_entry_price": (p.get("total_traded", 0) /
                                        max(1, abs(p.get("position", 0)))) / 100,
                    "realized_pnl": p.get("realized_pnl", 0) / 100,
                    "platform": "kalshi",
                })

            return positions

        except Exception as e:
            logger.error(f"Failed to get Kalshi positions: {e}")
            return []

    # ── Event Discovery (Kalshi-specific) ──────────────────────────────────

    async def get_events(self, limit: int = 50, status: str = "open") -> list[dict]:
        """
        Get Kalshi events (top-level groupings of markets).
        Useful for discovering market categories.
        """
        try:
            resp = await self._request(
                "GET", "/events",
                params={"status": status, "limit": limit},
            )
            resp.raise_for_status()
            return resp.json().get("events", [])
        except Exception as e:
            logger.error(f"Failed to get Kalshi events: {e}")
            return []

    async def get_event_markets(self, event_ticker: str) -> list[Market]:
        """Get all markets within a specific Kalshi event."""
        try:
            resp = await self._request(
                "GET", "/markets",
                params={"event_ticker": event_ticker, "status": "open"},
            )
            resp.raise_for_status()
            data = resp.json()

            markets = []
            for m in data.get("markets", []):
                market = self._parse_market(m)
                if market:
                    markets.append(market)

            return markets

        except Exception as e:
            logger.error(f"Failed to get Kalshi event markets: {e}")
            return []

    # ── Price Normalization ────────────────────────────────────────────────

    def normalize_price(self, raw_price: float) -> float:
        """Convert Kalshi cents to decimal. If already decimal, pass through."""
        if raw_price > 1.0:
            return raw_price / 100
        return raw_price

    # ── Cleanup ────────────────────────────────────────────────────────────

    async def disconnect(self) -> None:
        """Clean up HTTP client."""
        await self._http.aclose()
        logger.info("Disconnected from Kalshi")
