"""
High-Frequency Trading strategy for Kalshi 15-minute crypto markets.

Strategy: Momentum-based trading on BTC/ETH/SOL 15-minute binary options.
Markets: KXBTC15M, KXETH15M, KXSOL15M, KXDOGE15M

Each market asks: "Will [COIN] price go UP in the next 15 minutes?"
- YES = price goes up → payout $1.00
- NO = price stays flat or goes down → payout $1.00

Key insight: Markets refresh every 15 minutes, giving 96 trading opportunities per day.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from enum import Enum
from typing import Optional
import httpx

logger = logging.getLogger("chronos.crypto_hft")


class CryptoAsset(Enum):
    BTC = "KXBTC15M"
    ETH = "KXETH15M"
    SOL = "KXSOL15M"
    DOGE = "KXDOGE15M"


@dataclass
class CryptoPrice:
    """Real-time crypto price data."""
    symbol: str
    price: float
    timestamp: datetime
    change_1m: float = 0.0
    change_5m: float = 0.0
    change_15m: float = 0.0
    volume_24h: float = 0.0


@dataclass
class TradingSignal:
    """Trading signal for a 15-minute market."""
    asset: CryptoAsset
    market_ticker: str
    direction: str  # "YES" or "NO"
    confidence: float  # 0.0 to 1.0
    market_price: float  # Current market price for our direction
    edge: float  # Expected edge (confidence - market_price)
    expires_in_seconds: int
    reason: str


@dataclass
class TradeResult:
    """Result of a trade."""
    ticker: str
    direction: str
    contracts: int
    entry_price: float
    result: Optional[str] = None  # "yes" or "no"
    pnl: float = 0.0
    settled: bool = False


class CryptoPriceFetcher:
    """Fetch real-time crypto prices from public APIs."""

    def __init__(self):
        self._http = httpx.AsyncClient(timeout=10.0)
        self._price_history: dict[str, list[tuple[datetime, float]]] = {
            "BTC": [], "ETH": [], "SOL": [], "DOGE": []
        }

    async def get_prices(self) -> dict[str, CryptoPrice]:
        """Fetch current prices for all tracked assets."""
        prices = {}

        try:
            # Use CoinGecko API (free, no key required)
            url = "https://api.coingecko.com/api/v3/simple/price"
            params = {
                "ids": "bitcoin,ethereum,solana,dogecoin",
                "vs_currencies": "usd",
                "include_24hr_change": "true",
                "include_24hr_vol": "true",
            }

            resp = await self._http.get(url, params=params)
            if resp.status_code == 200:
                data = resp.json()
                now = datetime.now(timezone.utc)

                mappings = {
                    "bitcoin": ("BTC", CryptoAsset.BTC),
                    "ethereum": ("ETH", CryptoAsset.ETH),
                    "solana": ("SOL", CryptoAsset.SOL),
                    "dogecoin": ("DOGE", CryptoAsset.DOGE),
                }

                for gecko_id, (symbol, asset) in mappings.items():
                    if gecko_id in data:
                        price = data[gecko_id].get("usd", 0)
                        change_24h = data[gecko_id].get("usd_24h_change", 0)
                        volume = data[gecko_id].get("usd_24h_vol", 0)

                        # Store price history
                        self._price_history[symbol].append((now, price))
                        # Keep only last 20 minutes of data
                        cutoff = now - timedelta(minutes=20)
                        self._price_history[symbol] = [
                            (t, p) for t, p in self._price_history[symbol]
                            if t > cutoff
                        ]

                        # Calculate momentum
                        change_1m = self._calculate_change(symbol, minutes=1)
                        change_5m = self._calculate_change(symbol, minutes=5)
                        change_15m = self._calculate_change(symbol, minutes=15)

                        prices[symbol] = CryptoPrice(
                            symbol=symbol,
                            price=price,
                            timestamp=now,
                            change_1m=change_1m,
                            change_5m=change_5m,
                            change_15m=change_15m,
                            volume_24h=volume,
                        )

        except Exception as e:
            logger.error(f"Failed to fetch crypto prices: {e}")

        return prices

    def _calculate_change(self, symbol: str, minutes: int) -> float:
        """Calculate price change over the last N minutes."""
        history = self._price_history.get(symbol, [])
        if len(history) < 2:
            return 0.0

        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(minutes=minutes)

        # Find the earliest price after cutoff
        old_price = None
        for t, p in history:
            if t >= cutoff:
                old_price = p
                break

        if old_price is None or old_price == 0:
            return 0.0

        current_price = history[-1][1]
        return ((current_price - old_price) / old_price) * 100

    async def close(self):
        await self._http.aclose()


class CryptoHFTStrategy:
    """
    High-frequency trading strategy for 15-minute crypto markets.

    Uses momentum and mean-reversion signals to predict short-term price movement.
    """

    def __init__(self, kalshi_client, settings):
        self.client = kalshi_client
        self.settings = settings
        self.price_fetcher = CryptoPriceFetcher()

        # Strategy parameters (aggressive for small bankroll)
        self.min_edge = 0.02  # Minimum edge to take a trade (2%)
        self.max_position_pct = 0.15  # Max 15% of bankroll per trade
        self.min_time_remaining = 90  # Minimum 1.5 minutes before expiry

        # Active assets to trade
        self.active_assets = [CryptoAsset.BTC, CryptoAsset.ETH, CryptoAsset.SOL]

        # Track performance
        self.trades: list[TradeResult] = []
        self.total_pnl = 0.0

    async def get_open_markets(self) -> dict[CryptoAsset, dict]:
        """Get currently open 15-minute markets for each asset."""
        markets = {}

        for asset in self.active_assets:
            try:
                resp = await self.client._request("GET", "/markets", params={
                    "series_ticker": asset.value,
                    "status": "open",
                    "limit": 1
                })

                if resp.status_code == 200:
                    market_list = resp.json().get("markets", [])
                    if market_list:
                        markets[asset] = market_list[0]
            except Exception as e:
                logger.error(f"Failed to get {asset.value} markets: {e}")

        return markets

    def generate_signal(
        self,
        asset: CryptoAsset,
        market: dict,
        price_data: CryptoPrice
    ) -> Optional[TradingSignal]:
        """
        Generate a trading signal based on momentum and market pricing.

        Strategy logic:
        1. Calculate momentum direction from recent price changes
        2. Compare our estimated probability with market price
        3. If we have significant edge (confidence > market_price), signal a trade

        Safety rules:
        - Require meaningful momentum data (not all zeros)
        - Only trade when market prices are in reasonable range (0.20 - 0.80)
        - Require minimum confidence level
        """
        ticker = market.get("ticker", "")
        yes_ask = float(market.get("yes_ask_dollars", "0.50") or "0.50")
        yes_bid = float(market.get("yes_bid_dollars", "0.50") or "0.50")
        no_ask = float(market.get("no_ask_dollars", "0.50") or "0.50")
        no_bid = float(market.get("no_bid_dollars", "0.50") or "0.50")

        # Calculate time remaining
        close_time = market.get("expected_expiration_time", "")
        if close_time:
            try:
                ct = datetime.fromisoformat(close_time.replace("Z", "+00:00"))
                now = datetime.now(timezone.utc)
                secs_remaining = int((ct - now).total_seconds())
            except:
                secs_remaining = 0
        else:
            secs_remaining = 0

        # Skip if too close to expiry
        if secs_remaining < self.min_time_remaining:
            logger.debug(f"Skipping {asset.name}: too close to expiry ({secs_remaining}s)")
            return None

        # Skip if market is too one-sided (likely already decided)
        if yes_ask < 0.15 or yes_ask > 0.85:
            logger.debug(f"Skipping {asset.name}: market too one-sided (YES ask: {yes_ask})")
            return None

        # Skip if we don't have enough price history
        if price_data.change_1m == 0 and price_data.change_5m == 0:
            logger.debug(f"Skipping {asset.name}: insufficient price history")
            return None

        # === MOMENTUM SIGNAL ===
        # Weight recent momentum more heavily
        momentum_score = (
            price_data.change_1m * 0.5 +   # 50% weight on 1-min change
            price_data.change_5m * 0.3 +   # 30% weight on 5-min change
            price_data.change_15m * 0.2    # 20% weight on 15-min change
        )

        # Require minimum momentum to have any signal
        min_momentum = 0.02  # 0.02% minimum price change (more sensitive)
        if abs(momentum_score) < min_momentum:
            logger.debug(f"Skipping {asset.name}: momentum too weak ({momentum_score:.4f})")
            return None

        # Convert momentum to probability estimate
        # Sigmoid-like transformation: strong momentum → higher confidence
        if momentum_score > 0:
            # Bullish momentum → bet YES (price will go up)
            direction = "YES"
            # Scale momentum to confidence: +0.5% momentum → ~55% confidence
            raw_confidence = 0.5 + min(0.3, momentum_score * 0.1)
            market_price = yes_ask
        else:
            # Bearish momentum → bet NO (price will go down)
            direction = "NO"
            raw_confidence = 0.5 + min(0.3, abs(momentum_score) * 0.1)
            market_price = no_ask

        # Add slight mean-reversion adjustment for extreme moves
        if abs(momentum_score) > 2.0:  # Very strong move
            # Reduce confidence as extreme moves often reverse
            raw_confidence -= 0.05

        # Minimum confidence threshold
        min_confidence = 0.52
        if raw_confidence < min_confidence:
            logger.debug(f"Skipping {asset.name}: confidence too low ({raw_confidence:.2%})")
            return None

        # Calculate edge
        edge = raw_confidence - market_price

        # Only signal if we have meaningful positive edge
        if edge < self.min_edge:
            logger.debug(f"Skipping {asset.name}: edge too small ({edge:.2%})")
            return None

        # Sanity check: don't bet against very strong market consensus
        if market_price < 0.25 and direction == "YES":
            logger.debug(f"Skipping {asset.name}: market strongly says NO")
            return None
        if market_price < 0.25 and direction == "NO":
            logger.debug(f"Skipping {asset.name}: market strongly says YES")
            return None

        reason = (
            f"{price_data.symbol} momentum: 1m={price_data.change_1m:.2f}%, "
            f"5m={price_data.change_5m:.2f}%, 15m={price_data.change_15m:.2f}%"
        )

        return TradingSignal(
            asset=asset,
            market_ticker=ticker,
            direction=direction,
            confidence=raw_confidence,
            market_price=market_price,
            edge=edge,
            expires_in_seconds=secs_remaining,
            reason=reason,
        )

    async def execute_trade(
        self,
        signal: TradingSignal,
        bankroll: float
    ) -> Optional[TradeResult]:
        """Execute a trade based on the signal."""
        from core.market import Side

        # Position sizing: Kelly Criterion (simplified)
        # f* = (bp - q) / b where b=odds, p=win prob, q=loss prob
        # For binary options: b = (1/price - 1)
        if signal.direction == "YES":
            odds = (1.0 / signal.market_price) - 1
        else:
            odds = (1.0 / signal.market_price) - 1

        kelly_fraction = (odds * signal.confidence - (1 - signal.confidence)) / odds
        kelly_fraction = max(0, min(kelly_fraction, 0.5))  # Cap at 50%

        # Apply position size limit
        position_fraction = min(kelly_fraction, self.max_position_pct)
        position_usd = bankroll * position_fraction

        # Calculate contracts
        contracts = int(position_usd / signal.market_price)
        contracts = max(1, contracts)  # At least 1 contract

        logger.info(
            f"Executing {signal.direction} trade on {signal.asset.name}: "
            f"{contracts} contracts @ ${signal.market_price:.2f} "
            f"(edge: {signal.edge:.1%}, Kelly: {kelly_fraction:.1%})"
        )

        # Place the order
        market_id = f"{signal.market_ticker}:{signal.direction.lower()}"
        result = await self.client.place_order(
            market_id=market_id,
            side=Side.BUY,
            price=signal.market_price,
            size=contracts * signal.market_price,
        )

        if "error" in result:
            logger.error(f"Order failed: {result['error']}")
            return None

        trade = TradeResult(
            ticker=signal.market_ticker,
            direction=signal.direction,
            contracts=contracts,
            entry_price=signal.market_price,
        )
        self.trades.append(trade)

        return trade

    async def check_settled_trades(self):
        """Check for settled trades and update P&L."""
        for trade in self.trades:
            if trade.settled:
                continue

            try:
                resp = await self.client._request(
                    "GET", f"/markets/{trade.ticker}"
                )
                if resp.status_code != 200:
                    continue

                market = resp.json().get("market", {})
                status = market.get("status", "")
                result = market.get("result", "")

                if status in ("settled", "finalized") and result:
                    trade.result = result
                    trade.settled = True

                    # Calculate P&L
                    if result.upper() == trade.direction:
                        # We won
                        trade.pnl = trade.contracts * (1.0 - trade.entry_price)
                    else:
                        # We lost
                        trade.pnl = -trade.contracts * trade.entry_price

                    self.total_pnl += trade.pnl

                    logger.info(
                        f"Trade settled: {trade.ticker} {trade.direction} → "
                        f"Result: {result.upper()} | P&L: ${trade.pnl:.2f}"
                    )

            except Exception as e:
                logger.error(f"Error checking trade {trade.ticker}: {e}")

    async def run_cycle(self) -> Optional[TradingSignal]:
        """
        Run one trading cycle:
        1. Fetch current crypto prices
        2. Get open 15-minute markets
        3. Generate signals
        4. Execute best trade (if any)
        """
        # Get current prices
        prices = await self.price_fetcher.get_prices()
        if not prices:
            logger.warning("No price data available")
            return None

        # Get open markets
        markets = await self.get_open_markets()
        if not markets:
            logger.warning("No open 15-minute markets")
            return None

        # Generate signals for each market
        signals = []
        for asset, market in markets.items():
            symbol = asset.name
            if symbol in prices:
                signal = self.generate_signal(asset, market, prices[symbol])
                if signal:
                    signals.append(signal)

        if not signals:
            logger.info("No trading signals generated")
            return None

        # Take the signal with highest edge
        best_signal = max(signals, key=lambda s: s.edge)

        logger.info(
            f"Best signal: {best_signal.asset.name} {best_signal.direction} "
            f"(edge: {best_signal.edge:.1%}, confidence: {best_signal.confidence:.1%})"
        )

        return best_signal

    async def close(self):
        """Cleanup resources."""
        await self.price_fetcher.close()

    def get_stats(self) -> dict:
        """Get trading statistics."""
        total_trades = len(self.trades)
        settled_trades = [t for t in self.trades if t.settled]
        wins = [t for t in settled_trades if t.pnl > 0]

        return {
            "total_trades": total_trades,
            "settled_trades": len(settled_trades),
            "wins": len(wins),
            "losses": len(settled_trades) - len(wins),
            "win_rate": len(wins) / len(settled_trades) if settled_trades else 0,
            "total_pnl": self.total_pnl,
        }
