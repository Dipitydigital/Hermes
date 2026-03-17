"""
Kalshi Logical Arbitrage Scanner

Scans for mathematically impossible pricing across Kalshi markets.
Same core logic as the Polymarket version, adapted for Kalshi's
event → market hierarchy and pricing structure.

Key opportunities on Kalshi:
1. COMPLEMENT MISMATCH: YES + NO don't sum to ~$1.00
2. SUBSET ARBITRAGE: Related markets with illogical pricing
3. EVENT-LEVEL MUTEX: Markets within the same event sum > 100%
   (Kalshi often groups mutually exclusive outcomes under one event)
"""

import logging
import time
from typing import Optional

from core.market import Market, TradeSignal, Side
from core.kalshi_client import KalshiClient
from strategies.base import BaseStrategy

logger = logging.getLogger("hermes.kalshi_logic_arb")

# Kalshi-specific subset patterns (ticker prefixes and question keywords)
KALSHI_SUBSET_PATTERNS = [
    # Political
    (["republican", "wins", "president"], ["trump", "wins", "president"]),
    (["democrat", "wins", "president"], ["harris", "wins", "president"]),
    (["democrat", "wins", "president"], ["biden", "wins", "president"]),
    # Economic
    (["gdp", "above", "2%"], ["gdp", "above", "3%"]),
    (["unemployment", "below", "5%"], ["unemployment", "below", "4%"]),
    (["inflation", "above", "2%"], ["inflation", "above", "3%"]),
    # Temporal
    (["by", "2027"], ["by", "2026"]),
    (["by", "december"], ["by", "june"]),
    (["by", "june"], ["by", "march"]),
    # Fed rates
    (["fed", "cuts", "rate"], ["fed", "cuts", "rate", "50"]),
    (["fed", "raises", "rate"], ["fed", "raises", "rate", "50"]),
]


class KalshiLogicArbScanner(BaseStrategy):
    """
    Scans Kalshi markets for logically impossible pricing.
    Focuses on event-level mutual exclusion (Kalshi's strongest arb source).
    """

    name = "kalshi_logic_arb"
    description = "Scan for risk-free logical arbitrage on Kalshi markets"

    def __init__(self, client, settings):
        super().__init__(client, settings)
        self._markets_cache: list[Market] = []
        self._last_scan = 0.0
        self._scan_interval = 120  # 2 minutes
        self._kalshi_client: Optional[KalshiClient] = None

    def set_kalshi_client(self, kalshi_client: KalshiClient):
        """Inject the Kalshi client."""
        self._kalshi_client = kalshi_client

    async def scan(self) -> list[TradeSignal]:
        """Scan Kalshi markets for logical mispricings."""
        if not self._active:
            return []

        now = time.time()
        if now - self._last_scan < self._scan_interval:
            return []
        self._last_scan = now

        if not self._kalshi_client:
            logger.warning("No Kalshi client — skipping logic arb scan")
            return []

        self._markets_cache = await self._kalshi_client.get_active_markets(limit=300)
        if not self._markets_cache:
            return []

        signals = []

        # Check 1: Complement mismatch within individual markets
        for market in self._markets_cache:
            signal = self._check_complement(market)
            if signal:
                signals.append(signal)

        # Check 2: Subset relationships
        subset_signals = self._check_subset_relationships()
        signals.extend(subset_signals)

        # Check 3: Event-level mutual exclusion
        # This is Kalshi's strongest arb source — events group exclusive outcomes
        event_signals = await self._check_event_mutex()
        signals.extend(event_signals)

        if signals:
            logger.info(
                f"[Kalshi] Logic arb found {len(signals)} opportunities "
                f"across {len(self._markets_cache)} markets"
            )
            self._signals_generated += len(signals)

        return signals

    async def evaluate(self, market: Market) -> Optional[TradeSignal]:
        """Evaluate a single market for complement mismatch."""
        return self._check_complement(market)

    def _check_complement(self, market: Market) -> Optional[TradeSignal]:
        """Check if YES + NO < $1.00 on a single Kalshi market."""
        total = market.yes_price + market.no_price

        if total < 0.98 and market.yes_price > 0.01 and market.no_price > 0.01:
            if market.yes_price < market.no_price:
                token_id = market.yes_token_id
                price = market.yes_price
            else:
                token_id = market.no_token_id
                price = market.no_price

            edge = (1.0 - total) / 2

            return TradeSignal(
                strategy=self.name,
                market_id=market.condition_id,
                token_id=token_id,
                side=Side.BUY,
                confidence=0.95,
                model_probability=1.0 - price + edge,
                market_price=price,
                edge=edge,
                reasoning=(
                    f"[Kalshi] Complement arb: YES({market.yes_price:.2f}) + "
                    f"NO({market.no_price:.2f}) = {total:.2f} < 1.00 | "
                    f"'{market.question[:60]}'"
                ),
                platform="kalshi",
            )

        return None

    def _check_subset_relationships(self) -> list[TradeSignal]:
        """Find Kalshi markets where a superset is priced below its subset."""
        signals = []

        for superset_kw, subset_kw in KALSHI_SUBSET_PATTERNS:
            superset_markets = self._find_matching_markets(superset_kw)
            subset_markets = self._find_matching_markets(subset_kw)

            for sup in superset_markets:
                for sub in subset_markets:
                    if sup.condition_id == sub.condition_id:
                        continue

                    if sup.yes_price < sub.yes_price - 0.03:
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
                                f"[Kalshi] Subset arb: '{sup.question[:40]}' at "
                                f"{sup.yes_price:.2f} < "
                                f"'{sub.question[:40]}' at {sub.yes_price:.2f}"
                            ),
                            platform="kalshi",
                        ))

        return signals

    async def _check_event_mutex(self) -> list[TradeSignal]:
        """
        Check for mutual exclusion overpricing within Kalshi events.

        Kalshi groups mutually exclusive outcomes under the same event
        (e.g., "Who will win the 2028 presidential election?").
        Their probabilities should sum to <= 100%.
        """
        signals = []

        # Group markets by event ticker (from tags)
        event_groups: dict[str, list[Market]] = {}
        for market in self._markets_cache:
            for tag in market.tags:
                if tag:
                    if tag not in event_groups:
                        event_groups[tag] = []
                    event_groups[tag].append(market)

        for event_ticker, markets in event_groups.items():
            if len(markets) < 2:
                continue

            total_prob = sum(m.yes_price for m in markets)

            # Kalshi takes ~5% in fees, so use 1.05 as threshold
            if total_prob > 1.05:
                markets_sorted = sorted(
                    markets, key=lambda m: m.yes_price, reverse=True
                )
                overpriced = markets_sorted[0]

                if overpriced.no_price < 0.90:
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
                            f"[Kalshi] Event mutex arb: {len(markets)} outcomes in "
                            f"'{event_ticker}' sum to {total_prob:.2f} (>1.0) | "
                            f"Fading '{overpriced.question[:50]}' at "
                            f"{overpriced.yes_price:.2f}"
                        ),
                        platform="kalshi",
                    ))

        return signals

    def _find_matching_markets(self, keywords: list[str]) -> list[Market]:
        """Find Kalshi markets whose questions contain all given keywords."""
        matches = []
        for market in self._markets_cache:
            q = (market.question + " " + market.description).lower()
            if all(kw.lower() in q for kw in keywords):
                matches.append(market)
        return matches
