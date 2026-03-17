"""
Cross-Platform Arbitrage Scanner

Scans for the same prediction market listed on BOTH Polymarket and Kalshi
with significantly different prices. When the same event is priced at
60% on one platform and 50% on the other, there's a structural arbitrage
opportunity.

This is the holy grail of multi-exchange prediction market trading:
  - Same question, different platforms, different prices
  - Buy cheap side on one platform, sell/fade on the other
  - Market-neutral if the question is truly identical

Challenges:
  - Question matching between platforms (fuzzy matching required)
  - Execution timing (need to fill on both sides near-simultaneously)
  - Fee structures differ (Kalshi ~5%, Polymarket ~2%)
"""

import logging
import time
from difflib import SequenceMatcher
from typing import Optional

from core.market import Market, TradeSignal, Side
from core.kalshi_client import KalshiClient
from core.client import PolymarketClient
from strategies.base import BaseStrategy

logger = logging.getLogger("hermes.cross_platform_arb")

# Minimum price divergence to consider (after fees)
# Kalshi: ~5% fee, Polymarket: ~2% fee
# So we need at least ~8% divergence to profit after fees on both sides
MIN_CROSS_PLATFORM_EDGE = 0.08

# Similarity threshold for matching questions across platforms
QUESTION_SIMILARITY_THRESHOLD = 0.65


class CrossPlatformArb(BaseStrategy):
    """
    Scans for price divergence between Polymarket and Kalshi
    on the same prediction market questions.
    """

    name = "cross_platform_arb"
    description = "Exploit price differences between Polymarket and Kalshi"

    def __init__(self, client, settings):
        super().__init__(client, settings)
        self._kalshi_client: Optional[KalshiClient] = None
        self._poly_client: Optional[PolymarketClient] = None
        self._last_scan = 0.0
        self._scan_interval = 180  # 3 minutes (rate-limit friendly)
        self._matched_pairs: list[dict] = []

    def set_kalshi_client(self, kalshi_client: KalshiClient):
        self._kalshi_client = kalshi_client

    def set_poly_client(self, poly_client: PolymarketClient):
        self._poly_client = poly_client

    async def scan(self) -> list[TradeSignal]:
        """
        Scan for cross-platform arbitrage opportunities.
        1. Fetch markets from both platforms
        2. Match similar questions using fuzzy matching
        3. Compare prices and generate signals where divergence > threshold
        """
        if not self._active:
            return []

        now = time.time()
        if now - self._last_scan < self._scan_interval:
            return []
        self._last_scan = now

        if not self._kalshi_client or not self._poly_client:
            logger.warning("Cross-platform arb requires both Kalshi and Polymarket clients")
            return []

        # Fetch markets from both platforms
        try:
            kalshi_markets = await self._kalshi_client.get_active_markets(limit=200)
            poly_markets = await self._poly_client.get_active_markets(limit=200)
        except Exception as e:
            logger.error(f"Failed to fetch markets for cross-platform scan: {e}")
            return []

        if not kalshi_markets or not poly_markets:
            return []

        # Match questions across platforms
        pairs = self._match_markets(kalshi_markets, poly_markets)
        self._matched_pairs = pairs

        if not pairs:
            logger.debug("No cross-platform market matches found")
            return []

        logger.info(f"Found {len(pairs)} cross-platform market pairs")

        # Check each pair for price divergence
        signals = []
        for pair in pairs:
            signal = self._evaluate_pair(pair)
            if signal:
                signals.append(signal)
                self._signals_generated += 1

        if signals:
            logger.info(f"Cross-platform arb: {len(signals)} opportunities found")

        return signals

    async def evaluate(self, market: Market) -> Optional[TradeSignal]:
        """Not applicable for cross-platform — scan handles everything."""
        return None

    def _match_markets(
        self, kalshi_markets: list[Market], poly_markets: list[Market]
    ) -> list[dict]:
        """
        Match similar questions between Kalshi and Polymarket using
        fuzzy string matching.

        Returns list of matched pairs with similarity scores.
        """
        pairs = []

        for km in kalshi_markets:
            k_question = self._normalize_question(km.question)
            if len(k_question) < 10:
                continue

            best_match = None
            best_score = 0.0

            for pm in poly_markets:
                p_question = self._normalize_question(pm.question)
                if len(p_question) < 10:
                    continue

                score = SequenceMatcher(None, k_question, p_question).ratio()

                if score > best_score:
                    best_score = score
                    best_match = pm

            if best_match and best_score >= QUESTION_SIMILARITY_THRESHOLD:
                pairs.append({
                    "kalshi": km,
                    "polymarket": best_match,
                    "similarity": best_score,
                })

        # Sort by similarity (most confident matches first)
        pairs.sort(key=lambda p: p["similarity"], reverse=True)
        return pairs

    def _normalize_question(self, question: str) -> str:
        """Normalize a market question for comparison."""
        q = question.lower().strip()
        # Remove common filler words that differ between platforms
        for word in ["will", "the", "a", "an", "?", "!", "."]:
            q = q.replace(word, "")
        # Collapse whitespace
        return " ".join(q.split())

    def _evaluate_pair(self, pair: dict) -> Optional[TradeSignal]:
        """
        Evaluate a matched pair for price divergence.

        Strategy: Buy YES on the cheaper platform if divergence > MIN_EDGE.
        We signal the cheaper side (better entry), and the user/executor
        can optionally hedge on the other platform.
        """
        km: Market = pair["kalshi"]
        pm: Market = pair["polymarket"]
        similarity = pair["similarity"]

        # Price divergence
        divergence = abs(km.yes_price - pm.yes_price)

        if divergence < MIN_CROSS_PLATFORM_EDGE:
            return None

        # Buy YES on whichever platform is cheaper
        if km.yes_price < pm.yes_price:
            # Kalshi is cheaper — buy YES on Kalshi
            cheap_market = km
            expensive_market = pm
            platform = "kalshi"
            token_id = km.yes_token_id
            market_price = km.yes_price
        else:
            # Polymarket is cheaper — buy YES on Polymarket
            cheap_market = pm
            expensive_market = km
            platform = "polymarket"
            token_id = pm.yes_token_id
            market_price = pm.yes_price

        # Model probability is the average (our best estimate of "true" price)
        model_prob = (km.yes_price + pm.yes_price) / 2
        edge = model_prob - market_price

        # Confidence scales with similarity and divergence
        confidence = min(0.90, similarity * 0.7 + divergence * 2.0)

        return TradeSignal(
            strategy=self.name,
            market_id=cheap_market.condition_id,
            token_id=token_id,
            side=Side.BUY,
            confidence=round(confidence, 2),
            model_probability=round(model_prob, 4),
            market_price=market_price,
            edge=round(edge, 4),
            reasoning=(
                f"Cross-platform arb: '{cheap_market.question[:50]}' | "
                f"Kalshi: {km.yes_price:.2f} vs Poly: {pm.yes_price:.2f} | "
                f"Divergence: {divergence:.2f} | "
                f"Similarity: {similarity:.2f} | "
                f"Buy on {platform}"
            ),
            platform=platform,
        )

    @property
    def matched_pairs(self) -> list[dict]:
        """Get the last set of matched cross-platform pairs."""
        return self._matched_pairs
