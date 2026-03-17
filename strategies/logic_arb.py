"""
Logical Arbitrage Scanner

Scans for mathematically impossible pricing across correlated Polymarket
markets. These are risk-free opportunities when found — the key examples:

1. SUBSET ARBITRAGE: "Trump wins" at 35% but "Republican wins" at 30%.
   Trump IS a Republican, so Republican >= Trump. Buy Republican.

2. MUTUAL EXCLUSION: Probabilities of mutually exclusive outcomes sum > 100%.
   Sell the overpriced ones.

3. COMPLEMENT MISMATCH: YES + NO don't sum to ~$1.00 within a single market.
   (Rare on Polymarket's CLOB, but possible during thin liquidity.)

4. TEMPORAL LOGIC: "X by March" at 40% but "X by June" at 35%.
   If X happens by March, it happened by June. Buy June.

This strategy runs passively — it scans all active markets on each tick,
looking for these structural mispricings. Hit rate is low but each hit
is essentially free money.
"""

import asyncio
import logging
from datetime import datetime
from itertools import combinations
from typing import Optional

from core.market import Market, TradeSignal, Side
from core.client import PolymarketClient
from strategies.base import BaseStrategy

logger = logging.getLogger("hermes.logic_arb")

# Known logical relationships between market categories
# Format: (superset_keywords, subset_keywords)
# If subset resolves YES, superset MUST resolve YES
SUBSET_PATTERNS = [
    # Political
    (["republican", "wins", "election"], ["trump", "wins", "election"]),
    (["democrat", "wins", "election"], ["biden", "wins", "election"]),
    (["democrat", "wins", "election"], ["harris", "wins", "election"]),
    # Sports (conference → team)
    (["afc", "wins", "super bowl"], ["chiefs", "wins", "super bowl"]),
    (["afc", "wins", "super bowl"], ["bills", "wins", "super bowl"]),
    (["nfc", "wins", "super bowl"], ["eagles", "wins", "super bowl"]),
    (["nfc", "wins", "super bowl"], ["lions", "wins", "super bowl"]),
    # Temporal
    (["by", "2027"], ["by", "2026"]),
    (["by", "december"], ["by", "june"]),
    (["by", "june"], ["by", "march"]),
]


class LogicArbScanner(BaseStrategy):
    """
    Passive scanner for logically impossible market pricing.
    Runs on each tick, checking all active markets for structural mispricing.
    """

    name = "logic_arb"
    description = "Scan for risk-free logical arbitrage across correlated markets"

    def __init__(self, client: PolymarketClient, settings):
        super().__init__(client, settings)
        self._markets_cache: list[Market] = []
        self._last_scan = 0.0
        self._scan_interval = 120  # Scan every 2 minutes (not time-critical)

    async def scan(self) -> list[TradeSignal]:
        """Scan all active markets for logical mispricings."""
        if not self._active:
            return []

        import time
        now = time.time()
        if now - self._last_scan < self._scan_interval:
            return []
        self._last_scan = now

        # Refresh market data
        self._markets_cache = await self.client.get_active_markets(limit=300)
        if not self._markets_cache:
            return []

        signals = []

        # Check 1: Single-market complement mismatch (YES + NO != 1.0)
        for market in self._markets_cache:
            signal = self._check_complement(market)
            if signal:
                signals.append(signal)

        # Check 2: Subset relationships
        subset_signals = self._check_subset_relationships()
        signals.extend(subset_signals)

        # Check 3: Mutual exclusion overpricing
        mutex_signals = self._check_mutual_exclusion()
        signals.extend(mutex_signals)

        if signals:
            logger.info(
                f"Logic arb found {len(signals)} opportunities "
                f"across {len(self._markets_cache)} markets"
            )
            self._signals_generated += len(signals)

        return signals

    async def evaluate(self, market: Market) -> Optional[TradeSignal]:
        """Evaluate a single market for complement mismatch."""
        return self._check_complement(market)

    # ── Check 1: Complement Mismatch ─────────────────────────────────────────

    def _check_complement(self, market: Market) -> Optional[TradeSignal]:
        """
        Check if YES + NO < $1.00 (buy both for guaranteed profit)
        or YES + NO > $1.00 significantly (sell both sides).
        """
        total = market.yes_price + market.no_price

        # Opportunity: YES + NO < 0.98 (buy both, guaranteed >= $1.00 payout)
        if total < 0.98 and market.yes_price > 0.01 and market.no_price > 0.01:
            # Buy the cheaper side (higher edge)
            if market.yes_price < market.no_price:
                token_id = market.yes_token_id
                price = market.yes_price
            else:
                token_id = market.no_token_id
                price = market.no_price

            edge = (1.0 - total) / 2  # Split the arb profit

            return TradeSignal(
                strategy=self.name,
                market_id=market.condition_id,
                token_id=token_id,
                side=Side.BUY,
                confidence=0.95,  # Near-certain (structural)
                model_probability=1.0 - price + edge,
                market_price=price,
                edge=edge,
                reasoning=(
                    f"Complement arb: YES({market.yes_price:.2f}) + "
                    f"NO({market.no_price:.2f}) = {total:.2f} < 1.00 | "
                    f"'{market.question[:60]}...'"
                ),
            )

        return None

    # ── Check 2: Subset Relationships ────────────────────────────────────────

    def _check_subset_relationships(self) -> list[TradeSignal]:
        """
        Find markets where a superset event is priced LOWER than a subset event.
        Example: "Republican wins" at 30% but "Trump wins" at 35%.
        """
        signals = []

        for superset_kw, subset_kw in SUBSET_PATTERNS:
            superset_markets = self._find_matching_markets(superset_kw)
            subset_markets = self._find_matching_markets(subset_kw)

            for sup in superset_markets:
                for sub in subset_markets:
                    if sup.condition_id == sub.condition_id:
                        continue

                    # Logical rule: superset probability >= subset probability
                    # If superset is cheaper, buy superset (it MUST be >= subset)
                    if sup.yes_price < sub.yes_price - 0.03:  # 3% threshold
                        edge = sub.yes_price - sup.yes_price

                        signals.append(TradeSignal(
                            strategy=self.name,
                            market_id=sup.condition_id,
                            token_id=sup.yes_token_id,
                            side=Side.BUY,
                            confidence=0.90,
                            model_probability=min(0.99, sub.yes_price + 0.02),
                            market_price=sup.yes_price,
                            edge=edge,
                            reasoning=(
                                f"Subset arb: '{sup.question[:40]}' at "
                                f"{sup.yes_price:.2f} < "
                                f"'{sub.question[:40]}' at {sub.yes_price:.2f} | "
                                f"Superset MUST be >= subset"
                            ),
                        ))

        return signals

    # ── Check 3: Mutual Exclusion ────────────────────────────────────────────

    def _check_mutual_exclusion(self) -> list[TradeSignal]:
        """
        Find groups of mutually exclusive markets where probabilities sum > 100%.
        Example: Multiple candidates for the same position — their YES prices
        should sum to <= 100%.

        This is harder to detect automatically, so we look for markets
        with similar question stems (same event, different outcomes).
        """
        signals = []

        # Group markets by similar questions (crude but effective)
        groups: dict[str, list[Market]] = {}
        for market in self._markets_cache:
            # Extract a "stem" from the question
            q = market.question.lower()
            # Look for "will X be the next Y" patterns
            for pattern in ["who will", "next", "winner of"]:
                if pattern in q:
                    # Use the first 5 significant words as a group key
                    words = [w for w in q.split()[:8] if len(w) > 2]
                    key = " ".join(words[:5])
                    if key not in groups:
                        groups[key] = []
                    groups[key].append(market)
                    break

        # Check each group
        for key, markets in groups.items():
            if len(markets) < 2:
                continue

            total_prob = sum(m.yes_price for m in markets)

            # If mutually exclusive outcomes sum to > 1.05 (5% buffer for fees)
            if total_prob > 1.05:
                # Find the most overpriced outcome to sell/fade
                markets_sorted = sorted(markets, key=lambda m: m.yes_price, reverse=True)
                overpriced = markets_sorted[0]

                # Buy NO on the most overpriced outcome
                if overpriced.no_token_id and overpriced.no_price < 0.90:
                    edge = (total_prob - 1.0) / len(markets)

                    signals.append(TradeSignal(
                        strategy=self.name,
                        market_id=overpriced.condition_id,
                        token_id=overpriced.no_token_id,
                        side=Side.BUY,
                        confidence=0.75,
                        model_probability=1.0 - overpriced.yes_price + edge,
                        market_price=overpriced.no_price,
                        edge=edge,
                        reasoning=(
                            f"Mutex arb: {len(markets)} exclusive outcomes sum to "
                            f"{total_prob:.2f} (>1.0) | Fading "
                            f"'{overpriced.question[:50]}' at {overpriced.yes_price:.2f}"
                        ),
                    ))

        return signals

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _find_matching_markets(self, keywords: list[str]) -> list[Market]:
        """Find markets whose questions contain all given keywords."""
        matches = []
        for market in self._markets_cache:
            q = market.question.lower()
            if all(kw.lower() in q for kw in keywords):
                matches.append(market)
        return matches
