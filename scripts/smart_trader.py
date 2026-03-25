#!/usr/bin/env python3
"""
Smart trend-following trader for Kalshi 15-minute crypto markets.
Focus: HIGH PROBABILITY trades - bet WITH the market, not against it.
"""

import asyncio
import sys
from pathlib import Path
from datetime import datetime, timezone
from dataclasses import dataclass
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
logger = logging.getLogger("smart")
logging.getLogger("httpx").setLevel(logging.WARNING)


@dataclass
class Position:
    ticker: str
    asset: str
    direction: str
    contracts: int
    entry_price: float
    expires: datetime


class SmartTrader:
    """
    Trend-following trader that bets WITH market consensus.

    Strategy:
    - Only trade when market shows clear direction (>65% one way)
    - Bet WITH the favorite, not against
    - Small positions (max 5% bankroll)
    - Accept smaller profits for higher win rate
    """

    ASSETS = {
        "KXBTC15M": "BTC",
        "KXETH15M": "ETH",
        "KXSOL15M": "SOL",
        "KXDOGE15M": "DOGE",
    }

    def __init__(self, client: KalshiClient):
        self.client = client
        self.positions: dict[str, Position] = {}
        self.wins = 0
        self.losses = 0
        self.total_pnl = 0.0
        self.initial_balance = 0.0
        self.trades_placed = 0

    async def run(self):
        """Main loop."""
        self.initial_balance = await self.client.get_balance()
        logger.info(f"Smart Trader | Balance: ${self.initial_balance:.2f}")
        logger.info("Strategy: Bet WITH high-probability trends (>65%)")
        logger.info("=" * 50)

        cycle = 0
        while True:
            try:
                cycle += 1
                await self._cycle()

                # Status every minute
                if cycle % 6 == 0:
                    bal = await self.client.get_balance()
                    pnl = bal - self.initial_balance
                    wr = self.wins / (self.wins + self.losses) if (self.wins + self.losses) > 0 else 0
                    logger.info(
                        f"Balance: ${bal:.2f} | P&L: ${pnl:+.2f} | "
                        f"Record: {self.wins}W-{self.losses}L ({wr:.0%}) | "
                        f"Open: {len(self.positions)}"
                    )

                await asyncio.sleep(10)

            except Exception as e:
                logger.error(f"Error: {e}")
                await asyncio.sleep(10)

    async def _cycle(self):
        """One trading cycle."""
        # Check settlements first
        await self._check_settlements()

        # Look for new trades
        for series, name in self.ASSETS.items():
            if series in [p.asset for p in self.positions.values()]:
                continue  # Already have position in this asset

            await self._evaluate(series, name)

    async def _evaluate(self, series: str, name: str):
        """Look for high-probability trade."""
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

            # Parse prices
            yes_ask = float(m.get("yes_ask_dollars", "0.50") or "0.50")
            no_ask = float(m.get("no_ask_dollars", "0.50") or "0.50")

            # Time check
            close = m.get("expected_expiration_time", "")
            if not close:
                return
            ct = datetime.fromisoformat(close.replace("Z", "+00:00"))
            secs_left = (ct - datetime.now(timezone.utc)).total_seconds()

            if secs_left < 120:  # Need at least 2 min
                return

            # === SMART STRATEGY ===
            # Only trade HIGH PROBABILITY setups
            # Bet WITH the market consensus

            direction = None
            price = 0.0
            prob = 0.0

            if yes_ask >= 0.65:
                # Market strongly favors YES - bet YES
                direction = "YES"
                price = yes_ask
                prob = yes_ask
            elif no_ask >= 0.65:
                # Market strongly favors NO - bet NO
                direction = "NO"
                price = no_ask
                prob = no_ask
            else:
                # Market uncertain - SKIP
                return

            # Position sizing: max 5% of bankroll, 1-2 contracts
            balance = await self.client.get_balance()
            max_spend = balance * 0.05
            contracts = max(1, min(2, int(max_spend / price)))

            if contracts < 1 or balance < 1.0:
                return

            # Place trade
            result = await self.client.place_order(
                market_id=f"{ticker}:{direction.lower()}",
                side=Side.BUY,
                price=price,
                size=contracts * price,
            )

            if "error" in result:
                return

            order = result.get("order", {})
            filled = int(float(order.get("fill_count_fp", 0)))

            if filled > 0:
                self.positions[ticker] = Position(
                    ticker=ticker,
                    asset=series,
                    direction=direction,
                    contracts=filled,
                    entry_price=price,
                    expires=ct,
                )
                self.trades_placed += 1

                mins = secs_left / 60
                logger.info(
                    f"TRADE: {name} {direction} {filled}x @ ${price:.2f} "
                    f"({prob:.0%} prob) | {mins:.0f}m left"
                )

        except Exception as e:
            logger.error(f"Evaluate error {name}: {e}")

    async def _check_settlements(self):
        """Check for settled positions."""
        to_remove = []

        for ticker, pos in list(self.positions.items()):
            try:
                resp = await self.client._request("GET", f"/markets/{ticker}")
                if resp.status_code != 200:
                    continue

                m = resp.json().get("market", {})
                status = m.get("status", "")
                result = m.get("result", "")

                if status in ("settled", "finalized") and result:
                    to_remove.append(ticker)

                    won = result.upper() == pos.direction
                    name = self.ASSETS.get(pos.asset, pos.asset)

                    if won:
                        pnl = pos.contracts * (1.0 - pos.entry_price)
                        self.wins += 1
                        self.total_pnl += pnl
                        logger.info(f"WIN ✓: {name} {pos.direction} → {result.upper()} | +${pnl:.2f}")
                    else:
                        pnl = pos.contracts * pos.entry_price
                        self.losses += 1
                        self.total_pnl -= pnl
                        logger.info(f"LOSS ✗: {name} {pos.direction} → {result.upper()} | -${pnl:.2f}")

            except Exception as e:
                logger.error(f"Settlement error: {e}")

        for ticker in to_remove:
            del self.positions[ticker]


async def main():
    settings = Settings()
    client = KalshiClient(settings)

    print("=" * 50)
    print("SMART TREND-FOLLOWING TRADER")
    print("Strategy: Bet WITH market (>65% favorites)")
    print("=" * 50)

    await client.connect()
    trader = SmartTrader(client)

    try:
        await trader.run()
    except KeyboardInterrupt:
        pass
    finally:
        bal = await client.get_balance()
        print(f"\nFinal: ${bal:.2f} | P&L: ${bal - trader.initial_balance:+.2f}")
        print(f"Record: {trader.wins}W-{trader.losses}L")
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
