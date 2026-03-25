#!/usr/bin/env python3
"""
Edge-Based Trader for Kalshi Markets
Incorporates learnings from safe_compounder strategy:
- NO-side focus for near-certain outcomes
- Edge-based entry (true_prob - price > MIN_EDGE)
- Category filtering (skip sports, entertainment, mentions)
- Market confidence scoring (orderbook depth, spread, volume)
- Half-Kelly position sizing
- Maker orders (limit at ask - 1¢)
- Duplicate position/order prevention
"""

import asyncio
import sys
from pathlib import Path
from datetime import datetime, timezone
from dataclasses import dataclass
from typing import Optional, Tuple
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
logger = logging.getLogger("edge")
logging.getLogger("httpx").setLevel(logging.WARNING)

# =============================================================================
# CONFIGURATION - Learned from safe_compounder
# =============================================================================

# Skip unpredictable categories
SKIP_PREFIXES = [
    # Sports
    "KXNBA", "KXNFL", "KXNHL", "KXMLB", "KXUFC", "KXPGA", "KXATP",
    "KXEPL", "KXUCL", "KXLIGA", "KXSERIE", "KXBUNDES", "KXLIGUE",
    "KXWC", "KXCHESS", "KXBELGIAN", "KXEFL", "KXSUPER",
    "KXBIG10", "KXBIG12", "KXACC", "KXSEC", "KXAAC", "KXBIGEAST",
    "KXNCAAM", "KXCOACH", "KXWOWHOCKEY",
    # Entertainment
    "KXMARMAD", "KXMAKEMARMAD", "KXWMARMAD",
    "KXPERFORM", "KXACTOR", "KXBOND-", "KXOSCAR", "KXBAFTA", "KXSAG",
    "KXSNL", "KXSURVIVOR", "KXTRAITORS", "KXDAILY",
    "KXALBUM", "KXSONG", "KX1SONG", "KX20SONG", "KXTOUR-",
    "KXFEATURE", "KXGTA", "KXMV", "KXLAMIN", "KXWHATSON",
    # Mentions (random/unpredictable)
    "KXMENTION", "KXTMENTION", "KXTRUMPMENTION", "KXTRUMPSAY",
    "KXSPEECH", "KXTSPEECH", "KXADDRESS", "KXRT-",
]

SKIP_TITLE_PHRASES = ["mention", "say in", "speech mention", "address mention"]

# Thresholds (in dollars 0.00-1.00)
MIN_VOLUME = 10
MIN_NO_ASK = 0.80          # Lowest NO ask must be > 80¢
MIN_EDGE = 0.05            # Edge must be > 5¢
MAX_YES_LAST = 0.20        # Only consider if YES ≤ 20¢ (NO ≥ 80%)
MIN_CONFIDENCE = 0.40      # Market confidence threshold
MAX_POSITION_PCT = 0.10    # Max 10% of portfolio per position
KELLY_FRACTION = 0.50      # Half-Kelly
MIN_TIME_MINUTES = 5       # Minimum time before expiry


@dataclass
class Position:
    ticker: str
    side: str  # "no" or "yes"
    contracts: int
    entry_price: float
    true_prob: float
    edge: float
    expires: datetime


# =============================================================================
# CORE MATH - From safe_compounder
# =============================================================================

def should_skip(ticker: str, title: str = "") -> bool:
    """Check if market should be skipped based on category."""
    upper = ticker.upper()
    if any(upper.startswith(p.upper()) for p in SKIP_PREFIXES):
        return True
    title_lower = title.lower()
    if any(phrase in title_lower for phrase in SKIP_TITLE_PHRASES):
        return True
    return False


def estimate_true_no_prob(yes_last: float, hours_to_expiry: float) -> float:
    """
    Estimate true NO probability based on YES last price and time to expiry.
    Lower YES price + less time = higher certainty of NO winning.
    """
    base_prob = 1.0 - yes_last

    if hours_to_expiry <= 0:
        return base_prob

    # Time decay amplifies certainty
    if hours_to_expiry <= 24:
        if yes_last <= 0.05:
            return min(0.99, base_prob + 0.04)
        elif yes_last <= 0.10:
            return min(0.98, base_prob + 0.03)
        elif yes_last <= 0.15:
            return min(0.97, base_prob + 0.02)
        else:
            return min(0.96, base_prob + 0.01)
    elif hours_to_expiry <= 72:
        if yes_last <= 0.05:
            return min(0.99, base_prob + 0.03)
        elif yes_last <= 0.10:
            return min(0.97, base_prob + 0.02)
        else:
            return base_prob + 0.01
    elif hours_to_expiry <= 168:
        if yes_last <= 0.05:
            return min(0.98, base_prob + 0.02)
        elif yes_last <= 0.10:
            return min(0.96, base_prob + 0.01)
        else:
            return base_prob
    else:
        if yes_last <= 0.03:
            return min(0.97, base_prob + 0.01)
        return base_prob


def kelly_fraction(prob_win: float, payout_ratio: float) -> float:
    """Calculate Kelly fraction for position sizing."""
    if payout_ratio <= 0 or prob_win <= 0:
        return 0.0
    prob_lose = 1.0 - prob_win
    f = (prob_win * payout_ratio - prob_lose) / payout_ratio
    return max(0.0, f)


def market_confidence_score(orderbook: dict, market: dict) -> Tuple[float, str]:
    """
    Calculate market confidence based on orderbook quality.
    Returns (score 0-1, reason).
    """
    reasons = []

    # Parse orderbook - handle both formats
    no_side = orderbook.get("no", [])
    yes_side = orderbook.get("yes", [])

    # Calculate depth
    all_levels = []
    for price_str, qty_str in yes_side:
        try:
            price = float(price_str)
            qty = int(float(qty_str))
            if price > 1.0:  # cents to dollars
                price = price / 100.0
            all_levels.append((1.0 - price, qty))  # Convert YES to NO price
        except (ValueError, TypeError):
            continue

    for price_str, qty_str in no_side:
        try:
            price = float(price_str)
            qty = int(float(qty_str))
            if price > 1.0:
                price = price / 100.0
            all_levels.append((price, qty))
        except (ValueError, TypeError):
            continue

    if all_levels:
        best_ask = min(p for p, q in all_levels)
        total_vol = sum(q for _, q in all_levels)
        vol_within_3c = sum(q for p, q in all_levels if p <= best_ask + 0.03)
        depth_ratio = vol_within_3c / max(total_vol, 1)
    else:
        depth_ratio = 0.0
        reasons.append("no book")

    # Calculate spread
    best_no_ask = None
    if yes_side:
        try:
            highest_yes_bid = max(float(p) for p, q in yes_side)
            if highest_yes_bid > 1.0:
                highest_yes_bid = highest_yes_bid / 100.0
            best_no_ask = 1.0 - highest_yes_bid
        except (ValueError, TypeError):
            pass

    best_no_bid = 0
    if no_side:
        try:
            best_no_bid = max(float(p) for p, q in no_side)
            if best_no_bid > 1.0:
                best_no_bid = best_no_bid / 100.0
        except (ValueError, TypeError):
            pass

    if best_no_ask and best_no_bid > 0:
        spread = best_no_ask - best_no_bid
        spread_pct = spread / max(best_no_ask, 0.01)
        spread_score = max(0, 1.0 - (spread_pct / 0.10))
        if spread_pct > 0.05:
            reasons.append("wide spread")
    else:
        spread_score = 0.3
        if not reasons:
            reasons.append("unclear spread")

    # Volume score
    volume = float(market.get("volume", 0) or 0)
    # Try new format
    if volume == 0:
        volume = float(market.get("volume_fp", 0) or 0)

    hours_to_expiry = market.get("_hours_to_expiry", 24)
    vol_per_hour = volume / max(hours_to_expiry, 1)
    volume_score = min(1.0, vol_per_hour / 5.0)
    if vol_per_hour < 1:
        reasons.append("thin volume")

    # Stability score
    yes_last = float(market.get("last_price_dollars", 0) or market.get("yes_last", 0) or 0)
    if yes_last > 1.0:
        yes_last = yes_last / 100.0

    if best_no_ask:
        price_gap = abs(best_no_ask - (1.0 - yes_last))
        stability_score = max(0, 1.0 - (price_gap / 0.15))
        if price_gap > 0.08:
            reasons.append("price gap")
    else:
        stability_score = 0.3

    # Weighted score
    score = (
        depth_ratio * 0.30 +
        spread_score * 0.30 +
        volume_score * 0.25 +
        stability_score * 0.15
    )

    reason_str = ", ".join(reasons) if reasons else "ok"
    return round(score, 3), reason_str


# =============================================================================
# EDGE TRADER
# =============================================================================

class EdgeTrader:
    """
    Edge-based trader using safe_compounder principles.
    NO-side focus, edge requirement, Kelly sizing, maker orders.
    """

    def __init__(self, client: KalshiClient, dry_run: bool = False):
        self.client = client
        self.dry_run = dry_run
        self.positions: dict[str, Position] = {}
        self.order_tickers: set[str] = set()  # Prevent duplicates
        self.wins = 0
        self.losses = 0
        self.total_pnl = 0.0
        self.initial_balance = 0.0
        self.trades_placed = 0

    async def run(self):
        """Main trading loop."""
        self.initial_balance = await self.client.get_balance()

        logger.info("=" * 60)
        logger.info("EDGE TRADER - Safe Compounder Strategy")
        logger.info(f"Balance: ${self.initial_balance:.2f}")
        logger.info(f"Rules: NO-side | edge > {MIN_EDGE*100:.0f}¢ | YES ≤ {MAX_YES_LAST*100:.0f}¢ | Kelly {KELLY_FRACTION*100:.0f}%")
        logger.info(f"Mode: {'DRY RUN' if self.dry_run else 'LIVE'}")
        logger.info("=" * 60)

        cycle = 0
        while True:
            try:
                cycle += 1
                await self._cycle()

                # Status every 2 minutes
                if cycle % 12 == 0:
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
                logger.error(f"Cycle error: {e}")
                await asyncio.sleep(10)

    async def _cycle(self):
        """One trading cycle: check settlements, scan for opportunities."""
        await self._check_settlements()
        await self._scan_markets()

    async def _scan_markets(self):
        """Scan all markets for edge opportunities."""
        try:
            # Fetch open markets
            resp = await self.client._request("GET", "/markets", params={
                "status": "open",
                "limit": 100
            })

            if resp.status_code != 200:
                return

            markets = resp.json().get("markets", [])
            candidates = []

            for m in markets:
                ticker = m.get("ticker", "")
                title = m.get("title", "")

                # Skip filtered categories
                if should_skip(ticker, title):
                    continue

                # Skip if already have position/order
                if ticker in self.positions or ticker in self.order_tickers:
                    continue

                # Parse YES last price
                yes_last = float(m.get("last_price_dollars", 0) or m.get("yes_bid", 0) or 0)
                if yes_last > 1.0:
                    yes_last = yes_last / 100.0

                # Only consider if YES ≤ MAX_YES_LAST (high NO probability)
                if yes_last > MAX_YES_LAST or yes_last <= 0:
                    continue

                # Check volume
                volume = int(float(m.get("volume", 0) or m.get("volume_fp", 0) or 0))
                if volume < MIN_VOLUME:
                    continue

                # Check time to expiry
                close_time = m.get("close_time", "") or m.get("expected_expiration_time", "")
                if not close_time:
                    continue

                try:
                    expiry = datetime.fromisoformat(close_time.replace("Z", "+00:00"))
                    hours_to_expiry = (expiry - datetime.now(timezone.utc)).total_seconds() / 3600
                except Exception:
                    continue

                if hours_to_expiry < MIN_TIME_MINUTES / 60:
                    continue

                # Estimate true NO probability
                true_no_prob = estimate_true_no_prob(yes_last, hours_to_expiry)

                candidates.append({
                    **m,
                    "_yes_last": yes_last,
                    "_true_no_prob": true_no_prob,
                    "_hours_to_expiry": hours_to_expiry,
                    "_volume": volume,
                    "_expiry": expiry,
                })

            # Check orderbooks for edge
            for c in candidates[:20]:  # Limit API calls
                await self._evaluate_candidate(c)
                await asyncio.sleep(0.15)

        except Exception as e:
            logger.error(f"Scan error: {e}")

    async def _evaluate_candidate(self, market: dict):
        """Evaluate a candidate market for edge opportunity."""
        ticker = market["ticker"]
        true_no_prob = market["_true_no_prob"]
        yes_last = market["_yes_last"]
        hours = market["_hours_to_expiry"]
        expiry = market["_expiry"]

        try:
            # Get orderbook
            ob_resp = await self.client._request("GET", f"/markets/{ticker}/orderbook", params={"depth": 10})
            if ob_resp.status_code != 200:
                return

            orderbook = ob_resp.json().get("orderbook", {})

            # Market confidence check
            conf_score, conf_reason = market_confidence_score(orderbook, market)
            if conf_score < MIN_CONFIDENCE:
                return

            # Find lowest NO ask (= 1 - highest YES bid)
            yes_bids = orderbook.get("yes", [])
            if not yes_bids:
                return

            try:
                highest_yes_bid = max(float(b[0]) for b in yes_bids)
                if highest_yes_bid > 1.0:
                    highest_yes_bid = highest_yes_bid / 100.0
                lowest_no_ask = 1.0 - highest_yes_bid
            except (ValueError, TypeError):
                return

            if lowest_no_ask < MIN_NO_ASK:
                return

            # Calculate edge
            edge = true_no_prob - lowest_no_ask
            if edge < MIN_EDGE:
                return

            # Our price: maker order at ask - 1¢
            our_price = lowest_no_ask - 0.01
            if our_price < MIN_NO_ASK:
                return

            # Position sizing with Kelly
            balance = await self.client.get_balance()
            max_position = balance * MAX_POSITION_PCT

            # Kelly calculation
            payout_ratio = (1.0 - our_price) / our_price
            kf = kelly_fraction(true_no_prob, payout_ratio)
            half_kelly = kf * KELLY_FRACTION
            kelly_position = balance * half_kelly

            position_value = min(kelly_position, max_position)
            contracts = max(1, int(position_value / our_price))
            contracts = min(contracts, 50)  # Cap at 50

            if contracts < 1 or balance < 1.0:
                return

            # Calculate potential profit
            profit_per = 1.0 - our_price
            total_profit = contracts * profit_per
            roi = profit_per / our_price * 100

            # Log opportunity
            title_short = market.get("title", "")[:50]
            logger.info(
                f"EDGE: NO {contracts}x @ {our_price*100:.0f}¢ | "
                f"ask:{lowest_no_ask*100:.0f}¢ EV:{true_no_prob*100:.0f}¢ edge:{edge*100:.0f}¢ | "
                f"+${total_profit:.2f} ({roi:.0f}%) | {hours:.1f}h | {ticker}"
            )

            # Place order
            if not self.dry_run:
                await self._place_order(
                    ticker=ticker,
                    side="no",
                    price=our_price,
                    contracts=contracts,
                    true_prob=true_no_prob,
                    edge=edge,
                    expiry=expiry,
                )
            else:
                logger.info(f"  [DRY RUN] Would place: {ticker}")
                self.order_tickers.add(ticker)

        except Exception as e:
            logger.error(f"Evaluate error {ticker}: {e}")

    async def _place_order(
        self,
        ticker: str,
        side: str,
        price: float,
        contracts: int,
        true_prob: float,
        edge: float,
        expiry: datetime,
    ):
        """Place a maker order."""
        try:
            # Use the client's place_order method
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
                    side=side,
                    contracts=filled,
                    entry_price=price,
                    true_prob=true_prob,
                    edge=edge,
                    expires=expiry,
                )
                self.trades_placed += 1
                logger.info(f"FILLED: NO {filled}x @ {price*100:.0f}¢ | edge:{edge*100:.0f}¢ | {ticker}")
            else:
                logger.info(f"RESTING: NO {contracts}x @ {price*100:.0f}¢ | {status} | {ticker}")

            self.order_tickers.add(ticker)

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

                    # NO wins if result is "no", loses if result is "yes"
                    won = result.lower() == pos.side

                    if won:
                        pnl = pos.contracts * (1.0 - pos.entry_price)
                        self.wins += 1
                        self.total_pnl += pnl
                        logger.info(
                            f"WIN: {pos.side.upper()} @ {pos.entry_price*100:.0f}¢ → {result.upper()} | "
                            f"+${pnl:.2f} | edge was {pos.edge*100:.0f}¢ | {ticker}"
                        )
                    else:
                        pnl = pos.contracts * pos.entry_price
                        self.losses += 1
                        self.total_pnl -= pnl
                        logger.info(
                            f"LOSS: {pos.side.upper()} @ {pos.entry_price*100:.0f}¢ → {result.upper()} | "
                            f"-${pnl:.2f} | {ticker}"
                        )

            except Exception as e:
                logger.error(f"Settlement check error: {e}")

        for ticker in to_remove:
            del self.positions[ticker]
            self.order_tickers.discard(ticker)


async def main():
    import argparse
    parser = argparse.ArgumentParser(description="Edge-based Kalshi trader")
    parser.add_argument("--dry-run", action="store_true", help="Paper trading mode")
    args = parser.parse_args()

    settings = Settings()
    client = KalshiClient(settings)

    print("=" * 60)
    print("EDGE TRADER - Safe Compounder Strategy")
    print(f"Mode: {'DRY RUN' if args.dry_run else 'LIVE'}")
    print("=" * 60)

    await client.connect()
    trader = EdgeTrader(client, dry_run=args.dry_run)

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
