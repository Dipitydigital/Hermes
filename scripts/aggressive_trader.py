#!/usr/bin/env python3
"""
Aggressive autonomous HFT bot for Kalshi 15-minute crypto markets.
Trades BTC, ETH, SOL, DOGE simultaneously. Targets 100+ trades per day.
"""

import asyncio
import sys
import random
from pathlib import Path
from datetime import datetime, timezone, timedelta
from dataclasses import dataclass, field
from typing import Optional
import logging

sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import Settings
from core.kalshi_client import KalshiClient
from core.market import Side

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("trader")

# Reduce httpx noise
logging.getLogger("httpx").setLevel(logging.WARNING)


@dataclass
class Position:
    ticker: str
    asset: str
    direction: str  # YES or NO
    contracts: int
    entry_price: float
    entry_time: datetime
    expires: datetime


@dataclass
class TradeStats:
    total_trades: int = 0
    wins: int = 0
    losses: int = 0
    total_pnl: float = 0.0

    @property
    def win_rate(self) -> float:
        settled = self.wins + self.losses
        return self.wins / settled if settled > 0 else 0.0


class AggressiveTrader:
    """
    Autonomous high-frequency trader for Kalshi crypto markets.

    Strategy: Trade all 15-minute crypto markets based on:
    - Market pricing (bet against extreme odds when they might be wrong)
    - Diversification (spread bets across BTC, ETH, SOL, DOGE)
    - Position limits (max exposure per market)
    """

    ASSETS = ["KXBTC15M", "KXETH15M", "KXSOL15M", "KXDOGE15M"]
    ASSET_NAMES = {"KXBTC15M": "BTC", "KXETH15M": "ETH", "KXSOL15M": "SOL", "KXDOGE15M": "DOGE"}

    def __init__(self, client: KalshiClient):
        self.client = client
        self.positions: dict[str, Position] = {}
        self.stats = TradeStats()
        self.initial_balance = 0.0
        self.last_market_check: dict[str, datetime] = {}

        # Trading parameters
        self.max_position_per_market = 0.10  # 10% of bankroll per market
        self.min_contracts = 1
        self.max_concurrent_positions = 8  # Can hold 8 positions at once
        self.min_time_before_expiry = 60  # Trade up to 1 min before expiry

    async def run(self):
        """Main trading loop - runs forever."""
        self.initial_balance = await self.client.get_balance()
        logger.info(f"Starting aggressive trader | Balance: ${self.initial_balance:.2f}")
        logger.info(f"Trading: {', '.join(self.ASSET_NAMES.values())}")
        logger.info("=" * 60)

        cycle = 0
        while True:
            try:
                cycle += 1
                await self._trading_cycle(cycle)
                await asyncio.sleep(5)  # Fast 5-second cycles

            except Exception as e:
                logger.error(f"Cycle error: {e}")
                await asyncio.sleep(10)

    async def _trading_cycle(self, cycle: int):
        """Single trading cycle - check all markets and positions."""

        # Check and settle any expired positions
        await self._check_settlements()

        # Get current balance
        balance = await self.client.get_balance()

        # Print status every 12 cycles (~1 minute)
        if cycle % 12 == 0:
            pnl = balance - self.initial_balance
            logger.info(
                f"[Cycle {cycle}] Balance: ${balance:.2f} | "
                f"P&L: ${pnl:+.2f} | "
                f"Positions: {len(self.positions)} | "
                f"Trades: {self.stats.total_trades} ({self.stats.wins}W-{self.stats.losses}L)"
            )

        # Skip if we have too many positions
        if len(self.positions) >= self.max_concurrent_positions:
            return

        # Check each asset for trading opportunities
        for series in self.ASSETS:
            # Skip if we already have a position in this market's current period
            if any(p.asset == series for p in self.positions.values()):
                continue

            await self._evaluate_and_trade(series, balance)

    async def _evaluate_and_trade(self, series: str, balance: float):
        """Evaluate a market and potentially place a trade."""
        try:
            resp = await self.client._request("GET", "/markets", params={
                "series_ticker": series,
                "status": "open",
                "limit": 1
            })

            if resp.status_code != 200:
                return

            markets = resp.json().get("markets", [])
            if not markets:
                return

            m = markets[0]
            ticker = m.get("ticker", "")

            # Skip if we've already evaluated this exact market recently
            last_check = self.last_market_check.get(ticker)
            if last_check and (datetime.now() - last_check).seconds < 30:
                return
            self.last_market_check[ticker] = datetime.now()

            # Parse market data
            yes_ask = float(m.get("yes_ask_dollars", "0.50") or "0.50")
            yes_bid = float(m.get("yes_bid_dollars", "0.50") or "0.50")
            no_ask = float(m.get("no_ask_dollars", "0.50") or "0.50")
            no_bid = float(m.get("no_bid_dollars", "0.50") or "0.50")

            # Time remaining
            close_time = m.get("expected_expiration_time", "")
            if not close_time:
                return

            ct = datetime.fromisoformat(close_time.replace("Z", "+00:00"))
            secs_remaining = (ct - datetime.now(timezone.utc)).total_seconds()

            if secs_remaining < self.min_time_before_expiry:
                return

            # === TRADING DECISION ===
            # Strategy: Look for value in the pricing
            # If YES is cheap (<40%) → consider buying YES (contrarian)
            # If YES is expensive (>60%) → consider buying NO (contrarian)
            # Add some randomness to diversify

            direction = None
            price = 0.0
            reason = ""

            # Contrarian strategy with randomness
            rand = random.random()

            if yes_ask <= 0.35:
                # YES is cheap - good value
                if rand < 0.7:  # 70% chance to take this trade
                    direction = "YES"
                    price = yes_ask
                    reason = f"YES undervalued at {yes_ask:.0%}"
            elif yes_ask >= 0.65:
                # YES is expensive - NO is good value
                if rand < 0.7:
                    direction = "NO"
                    price = no_ask
                    reason = f"NO undervalued at {no_ask:.0%}"
            elif 0.40 <= yes_ask <= 0.60:
                # Market is uncertain - flip a coin with slight edge detection
                if rand < 0.3:  # 30% chance to trade uncertain markets
                    if yes_ask < 0.50:
                        direction = "YES"
                        price = yes_ask
                        reason = f"Slight YES edge at {yes_ask:.0%}"
                    else:
                        direction = "NO"
                        price = no_ask
                        reason = f"Slight NO edge at {no_ask:.0%}"

            if not direction:
                return

            # Calculate position size
            position_value = balance * self.max_position_per_market
            contracts = max(self.min_contracts, int(position_value / price))

            # Cap contracts based on what we can afford
            max_affordable = int((balance * 0.9) / price)  # Keep 10% reserve
            contracts = min(contracts, max_affordable, 20)  # Max 20 contracts per trade

            if contracts < 1:
                return

            # Place the trade
            await self._place_trade(ticker, series, direction, contracts, price, ct, reason)

        except Exception as e:
            logger.error(f"Error evaluating {series}: {e}")

    async def _place_trade(
        self,
        ticker: str,
        series: str,
        direction: str,
        contracts: int,
        price: float,
        expires: datetime,
        reason: str
    ):
        """Place a trade and track the position."""
        asset_name = self.ASSET_NAMES.get(series, series)

        try:
            result = await self.client.place_order(
                market_id=f"{ticker}:{direction.lower()}",
                side=Side.BUY,
                price=price,
                size=contracts * price,
            )

            if "error" in result:
                logger.warning(f"Order failed: {result['error']}")
                return

            order = result.get("order", {})
            filled = int(float(order.get("fill_count_fp", contracts)))

            if filled > 0:
                self.positions[ticker] = Position(
                    ticker=ticker,
                    asset=series,
                    direction=direction,
                    contracts=filled,
                    entry_price=price,
                    entry_time=datetime.now(),
                    expires=expires,
                )

                self.stats.total_trades += 1
                mins_left = (expires - datetime.now(timezone.utc)).total_seconds() / 60

                logger.info(
                    f"TRADE #{self.stats.total_trades}: {asset_name} {direction} "
                    f"{filled}x @ ${price:.2f} | {reason} | {mins_left:.0f}m left"
                )

        except Exception as e:
            logger.error(f"Trade execution error: {e}")

    async def _check_settlements(self):
        """Check for settled positions and update P&L."""
        settled_tickers = []

        for ticker, pos in list(self.positions.items()):
            try:
                resp = await self.client._request("GET", f"/markets/{ticker}")
                if resp.status_code != 200:
                    continue

                m = resp.json().get("market", {})
                status = m.get("status", "")
                result = m.get("result", "")

                if status in ("settled", "finalized") and result:
                    settled_tickers.append(ticker)

                    # Calculate P&L
                    won = result.upper() == pos.direction
                    if won:
                        pnl = pos.contracts * (1.0 - pos.entry_price)
                        self.stats.wins += 1
                        emoji = "✓"
                    else:
                        pnl = -pos.contracts * pos.entry_price
                        self.stats.losses += 1
                        emoji = "✗"

                    self.stats.total_pnl += pnl
                    asset_name = self.ASSET_NAMES.get(pos.asset, pos.asset)

                    logger.info(
                        f"SETTLED {emoji}: {asset_name} {pos.direction} → {result.upper()} | "
                        f"P&L: ${pnl:+.2f} | Total: ${self.stats.total_pnl:+.2f}"
                    )

            except Exception as e:
                logger.error(f"Settlement check error for {ticker}: {e}")

        # Remove settled positions
        for ticker in settled_tickers:
            del self.positions[ticker]


async def main():
    settings = Settings()
    client = KalshiClient(settings)

    print("=" * 60)
    print("AGGRESSIVE AUTONOMOUS TRADER")
    print("=" * 60)
    print("Trading: BTC, ETH, SOL, DOGE (15-minute markets)")
    print("Target: 100+ trades per day")
    print("=" * 60)

    await client.connect()

    trader = AggressiveTrader(client)

    try:
        await trader.run()
    except KeyboardInterrupt:
        logger.info("Shutting down...")
    finally:
        balance = await client.get_balance()
        pnl = balance - trader.initial_balance

        print("\n" + "=" * 60)
        print("SESSION SUMMARY")
        print("=" * 60)
        print(f"Initial: ${trader.initial_balance:.2f}")
        print(f"Final: ${balance:.2f}")
        print(f"P&L: ${pnl:+.2f}")
        print(f"Trades: {trader.stats.total_trades}")
        print(f"Win Rate: {trader.stats.win_rate:.1%}")
        print("=" * 60)

        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
