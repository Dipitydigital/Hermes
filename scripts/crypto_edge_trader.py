#!/usr/bin/env python3
"""
Crypto Edge Trader for Kalshi 15-Minute Markets

Combines safe_compounder edge-based approach with crypto-specific logic:
- Focus on KXBTC15M, KXETH15M, KXSOL15M, KXDOGE15M
- Edge-based entry with time decay adjustment
- Kelly position sizing
- Both YES and NO side based on edge direction
- Maker orders for better fills
"""

import asyncio
import sys
from pathlib import Path
from datetime import datetime, timezone
from dataclasses import dataclass
from typing import Optional, Tuple, Dict, List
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
logger = logging.getLogger("crypto_edge")
logging.getLogger("httpx").setLevel(logging.WARNING)

# =============================================================================
# CONFIGURATION
# =============================================================================

CRYPTO_SERIES = {
    "KXBTC15M": "BTC",
    "KXETH15M": "ETH",
    "KXSOL15M": "SOL",
    "KXDOGE15M": "DOGE",
}

# Edge thresholds (in dollars 0.00-1.00)
MIN_EDGE = 0.05            # Minimum 5¢ edge required
MIN_PROB = 0.70            # Minimum probability for our side (70%)
MIN_CONFIDENCE = 0.35      # Market quality threshold
MAX_POSITION_PCT = 0.08    # Max 8% of portfolio per position
KELLY_FRACTION = 0.50      # Half-Kelly
MIN_TIME_MINUTES = 3       # At least 3 minutes before close
MAX_OPEN_POSITIONS = 4     # One per asset max


@dataclass
class Position:
    ticker: str
    asset: str
    side: str  # "yes" or "no"
    contracts: int
    entry_price: float
    true_prob: float
    edge: float
    expires: datetime


# =============================================================================
# PROBABILITY ESTIMATION FOR CRYPTO
# =============================================================================

def estimate_true_prob(market_prob: float, minutes_to_expiry: float, side: str) -> float:
    """
    Estimate true probability for crypto 15-min markets.
    As time runs out, prices become more accurate.

    For short-term crypto markets, we add a small bonus based on:
    - How extreme the current price is
    - How little time is left (more certainty as time decreases)
    """
    # Base probability from market
    base_prob = market_prob

    if minutes_to_expiry <= 0:
        return base_prob

    # Time decay factor: more confidence as time decreases
    # At 15 min: factor = 0, at 3 min: factor = 0.8, at 1 min: factor = 1.0
    time_factor = max(0, 1 - (minutes_to_expiry / 15))

    # Extreme price bonus: stronger signal when price is more extreme
    if market_prob >= 0.90:
        bonus = 0.03 * time_factor
    elif market_prob >= 0.80:
        bonus = 0.02 * time_factor
    elif market_prob >= 0.70:
        bonus = 0.01 * time_factor
    else:
        bonus = 0

    return min(0.99, base_prob + bonus)


def kelly_fraction_calc(prob_win: float, payout_ratio: float) -> float:
    """Calculate Kelly fraction for position sizing."""
    if payout_ratio <= 0 or prob_win <= 0:
        return 0.0
    prob_lose = 1.0 - prob_win
    f = (prob_win * payout_ratio - prob_lose) / payout_ratio
    return max(0.0, f)


def market_confidence(orderbook: dict, volume: int, minutes_left: float) -> Tuple[float, str]:
    """
    Quick confidence score for crypto markets.
    Simpler than safe_compounder since crypto markets are generally liquid.
    """
    reasons = []

    yes_side = orderbook.get("yes", [])
    no_side = orderbook.get("no", [])

    # Depth check
    total_depth = len(yes_side) + len(no_side)
    if total_depth < 4:
        depth_score = 0.3
        reasons.append("thin book")
    elif total_depth < 8:
        depth_score = 0.6
    else:
        depth_score = 1.0

    # Volume check (crypto should have decent volume)
    if volume < 50:
        vol_score = 0.4
        reasons.append("low volume")
    elif volume < 200:
        vol_score = 0.7
    else:
        vol_score = 1.0

    # Time check - avoid very last minute
    if minutes_left < 2:
        time_score = 0.3
        reasons.append("too close")
    elif minutes_left < 5:
        time_score = 0.7
    else:
        time_score = 1.0

    # Spread check
    spread_score = 0.7  # Default for crypto
    if yes_side and no_side:
        try:
            best_yes = max(float(b[0]) for b in yes_side)
            best_no = max(float(b[0]) for b in no_side)
            if best_yes > 1.0:
                best_yes /= 100
            if best_no > 1.0:
                best_no /= 100
            # Implied spread
            implied_spread = 1.0 - best_yes - best_no
            if implied_spread > 0.10:
                spread_score = 0.4
                reasons.append("wide spread")
            elif implied_spread < 0.05:
                spread_score = 1.0
        except:
            pass

    score = (depth_score * 0.25 + vol_score * 0.30 + time_score * 0.25 + spread_score * 0.20)
    reason = ", ".join(reasons) if reasons else "ok"

    return round(score, 3), reason


# =============================================================================
# CRYPTO EDGE TRADER
# =============================================================================

class CryptoEdgeTrader:
    """
    Edge-based trader for 15-minute crypto markets.
    Bets on the side with edge > MIN_EDGE.
    """

    def __init__(self, client: KalshiClient, dry_run: bool = False):
        self.client = client
        self.dry_run = dry_run
        self.positions: Dict[str, Position] = {}
        self.wins = 0
        self.losses = 0
        self.total_pnl = 0.0
        self.initial_balance = 0.0
        self.trades_placed = 0

    async def run(self):
        """Main trading loop."""
        self.initial_balance = await self.client.get_balance()

        logger.info("=" * 60)
        logger.info("CRYPTO EDGE TRADER - 15 Minute Markets")
        logger.info(f"Balance: ${self.initial_balance:.2f}")
        logger.info(f"Assets: {', '.join(CRYPTO_SERIES.values())}")
        logger.info(f"Rules: edge > {MIN_EDGE*100:.0f}¢ | prob > {MIN_PROB*100:.0f}% | Kelly {KELLY_FRACTION*100:.0f}%")
        logger.info(f"Mode: {'DRY RUN' if self.dry_run else 'LIVE'}")
        logger.info("=" * 60)

        cycle = 0
        while True:
            try:
                cycle += 1
                await self._cycle()

                # Status every minute
                if cycle % 6 == 0:
                    await self._log_status()

                await asyncio.sleep(10)

            except Exception as e:
                logger.error(f"Cycle error: {e}")
                await asyncio.sleep(10)

    async def _log_status(self):
        """Log current status."""
        bal = await self.client.get_balance()
        pnl = bal - self.initial_balance
        wr = self.wins / (self.wins + self.losses) if (self.wins + self.losses) > 0 else 0
        logger.info(
            f"Balance: ${bal:.2f} | P&L: ${pnl:+.2f} | "
            f"Record: {self.wins}W-{self.losses}L ({wr:.0%}) | "
            f"Open: {len(self.positions)}"
        )

    async def _cycle(self):
        """One trading cycle."""
        await self._check_settlements()

        # Don't exceed max positions
        if len(self.positions) >= MAX_OPEN_POSITIONS:
            return

        # Scan each crypto series
        for series, name in CRYPTO_SERIES.items():
            # Skip if already have position in this asset
            if any(p.asset == series for p in self.positions.values()):
                continue

            await self._evaluate_series(series, name)
            await asyncio.sleep(0.2)

    async def _evaluate_series(self, series: str, name: str):
        """Evaluate a crypto series for edge opportunities."""
        try:
            # Get latest market in series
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

            # Skip if already have order
            if ticker in self.positions:
                return

            # Parse prices
            yes_ask = float(m.get("yes_ask_dollars", "0.50") or "0.50")
            no_ask = float(m.get("no_ask_dollars", "0.50") or "0.50")
            yes_bid = float(m.get("yes_bid_dollars", "0.50") or "0.50")
            no_bid = float(m.get("no_bid_dollars", "0.50") or "0.50")

            # Get volume
            volume = int(float(m.get("volume", 0) or m.get("volume_fp", 0) or 0))

            # Time check
            close = m.get("expected_expiration_time", "")
            if not close:
                return

            try:
                expiry = datetime.fromisoformat(close.replace("Z", "+00:00"))
                minutes_left = (expiry - datetime.now(timezone.utc)).total_seconds() / 60
            except:
                return

            if minutes_left < MIN_TIME_MINUTES:
                return

            # Get orderbook for confidence check
            ob_resp = await self.client._request("GET", f"/markets/{ticker}/orderbook", params={"depth": 5})
            if ob_resp.status_code != 200:
                orderbook = {"yes": [], "no": []}
            else:
                orderbook = ob_resp.json().get("orderbook", {})

            # Confidence check
            conf, conf_reason = market_confidence(orderbook, volume, minutes_left)
            if conf < MIN_CONFIDENCE:
                return

            # Determine which side has edge
            # YES side: market thinks YES probability is yes_ask
            # NO side: market thinks NO probability is no_ask

            # Estimate true probabilities with time decay
            yes_true_prob = estimate_true_prob(yes_ask, minutes_left, "yes")
            no_true_prob = estimate_true_prob(no_ask, minutes_left, "no")

            # Calculate edge for each side
            # For YES: edge = true_yes_prob - yes_ask (what we pay)
            # For NO: edge = true_no_prob - no_ask
            yes_edge = yes_true_prob - yes_ask
            no_edge = no_true_prob - no_ask

            # Pick the side with better edge
            if yes_edge >= MIN_EDGE and yes_true_prob >= MIN_PROB and yes_edge >= no_edge:
                side = "yes"
                our_price = max(yes_bid + 0.01, yes_ask - 0.01)  # Maker order
                true_prob = yes_true_prob
                edge = yes_edge
            elif no_edge >= MIN_EDGE and no_true_prob >= MIN_PROB:
                side = "no"
                our_price = max(no_bid + 0.01, no_ask - 0.01)  # Maker order
                true_prob = no_true_prob
                edge = no_edge
            else:
                # No edge on either side
                return

            # Position sizing with Kelly
            balance = await self.client.get_balance()
            if balance < 1.0:
                return

            max_position = balance * MAX_POSITION_PCT
            payout_ratio = (1.0 - our_price) / our_price
            kf = kelly_fraction_calc(true_prob, payout_ratio)
            half_kelly = kf * KELLY_FRACTION
            kelly_position = balance * half_kelly

            position_value = min(kelly_position, max_position)
            contracts = max(1, int(position_value / our_price))
            contracts = min(contracts, 10)  # Cap for crypto

            # Calculate potential profit
            profit_per = 1.0 - our_price
            total_profit = contracts * profit_per
            roi = profit_per / our_price * 100

            logger.info(
                f"EDGE: {name} {side.upper()} {contracts}x @ {our_price*100:.0f}¢ | "
                f"prob:{true_prob*100:.0f}% edge:{edge*100:.0f}¢ | "
                f"+${total_profit:.2f} ({roi:.0f}%) | {minutes_left:.0f}m | {ticker}"
            )

            # Place order
            if not self.dry_run:
                await self._place_order(
                    ticker=ticker,
                    asset=series,
                    side=side,
                    price=our_price,
                    contracts=contracts,
                    true_prob=true_prob,
                    edge=edge,
                    expiry=expiry,
                )
            else:
                logger.info(f"  [DRY RUN] Would place: {ticker}")

        except Exception as e:
            logger.error(f"Evaluate error {name}: {e}")

    async def _place_order(
        self,
        ticker: str,
        asset: str,
        side: str,
        price: float,
        contracts: int,
        true_prob: float,
        edge: float,
        expiry: datetime,
    ):
        """Place a maker order."""
        try:
            result = await self.client.place_order(
                market_id=f"{ticker}:{side}",
                side=Side.BUY,
                price=price,
                size=contracts * price,
            )

            if "error" in result:
                logger.error(f"Order error: {result}")
                return

            order = result.get("order", {})
            filled = int(float(order.get("fill_count_fp", 0) or order.get("fill_count", 0) or 0))
            status = order.get("status", "unknown")

            if filled > 0:
                self.positions[ticker] = Position(
                    ticker=ticker,
                    asset=asset,
                    side=side,
                    contracts=filled,
                    entry_price=price,
                    true_prob=true_prob,
                    edge=edge,
                    expires=expiry,
                )
                self.trades_placed += 1
                name = CRYPTO_SERIES.get(asset, asset)
                logger.info(f"FILLED: {name} {side.upper()} {filled}x @ {price*100:.0f}¢ | edge:{edge*100:.0f}¢")
            else:
                logger.info(f"RESTING: {side.upper()} {contracts}x @ {price*100:.0f}¢ | {status}")

        except Exception as e:
            logger.error(f"Place order error: {e}")

    async def _check_settlements(self):
        """Check for settled positions and calculate P&L."""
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
                    name = CRYPTO_SERIES.get(pos.asset, pos.asset)

                    won = result.lower() == pos.side

                    if won:
                        pnl = pos.contracts * (1.0 - pos.entry_price)
                        self.wins += 1
                        self.total_pnl += pnl
                        logger.info(
                            f"WIN: {name} {pos.side.upper()} @ {pos.entry_price*100:.0f}¢ → {result.upper()} | "
                            f"+${pnl:.2f} | edge was {pos.edge*100:.0f}¢"
                        )
                    else:
                        pnl = pos.contracts * pos.entry_price
                        self.losses += 1
                        self.total_pnl -= pnl
                        logger.info(
                            f"LOSS: {name} {pos.side.upper()} @ {pos.entry_price*100:.0f}¢ → {result.upper()} | "
                            f"-${pnl:.2f}"
                        )

            except Exception as e:
                logger.error(f"Settlement check error: {e}")

        for ticker in to_remove:
            del self.positions[ticker]


async def main():
    import argparse
    parser = argparse.ArgumentParser(description="Crypto edge trader for 15-min markets")
    parser.add_argument("--dry-run", action="store_true", help="Paper trading mode")
    args = parser.parse_args()

    settings = Settings()
    client = KalshiClient(settings)

    print("=" * 60)
    print("CRYPTO EDGE TRADER - 15 Minute Markets")
    print(f"Mode: {'DRY RUN' if args.dry_run else 'LIVE'}")
    print("=" * 60)

    await client.connect()
    trader = CryptoEdgeTrader(client, dry_run=args.dry_run)

    try:
        await trader.run()
    except KeyboardInterrupt:
        pass
    finally:
        bal = await client.get_balance()
        print(f"\nFinal: ${bal:.2f} | P&L: ${bal - trader.initial_balance:+.2f}")
        print(f"Record: {trader.wins}W-{trader.losses}L")
        print(f"Total trades: {trader.trades_placed}")
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
