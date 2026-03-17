"""
Kalshi News Sniper Strategy

Same concept as the Polymarket news sniper — monitors real-time news feeds,
uses Claude to assess probability impact on active Kalshi markets, and
generates trade signals when model probability diverges from market price.

Key differences from Polymarket version:
  - Fetches markets from Kalshi API
  - Signals tagged with platform="kalshi"
  - Market matching adapted for Kalshi title format
  - Works with Kalshi's event → market hierarchy
"""

import asyncio
import hashlib
import logging
import time
from typing import Optional

import feedparser
import httpx

from core.market import Market, TradeSignal, Side
from core.kalshi_client import KalshiClient
from strategies.base import BaseStrategy

logger = logging.getLogger("hermes.kalshi_news_sniper")

ASSESSMENT_PROMPT = """You are a prediction market analyst. Given a news headline and a prediction market question, assess how this news affects the probability of the market resolving YES.

NEWS HEADLINE: {headline}
NEWS SUMMARY: {summary}
SOURCE: {source}
PUBLISHED: {published}

MARKET QUESTION: "{question}"
CURRENT MARKET PRICE (implied probability): {market_price:.1%}

Instructions:
1. Assess whether this news is RELEVANT to this market. If not, respond with "IRRELEVANT".
2. If relevant, estimate the TRUE probability of YES after incorporating this news.
3. Rate your confidence in this assessment (0.0 to 1.0).
4. Briefly explain your reasoning (1-2 sentences).

Respond in EXACTLY this format (no other text):
PROBABILITY: <float between 0.0 and 1.0>
CONFIDENCE: <float between 0.0 and 1.0>
DIRECTION: <BUY_YES or BUY_NO or HOLD>
REASONING: <brief explanation>

If irrelevant:
IRRELEVANT
REASONING: <why not relevant>"""


class KalshiNewsSniper(BaseStrategy):
    """
    AI-powered news sniping strategy for Kalshi markets.

    Uses Claude to rapidly assess breaking news impact on active
    Kalshi prediction markets. Trades when model probability
    diverges from market price beyond a configurable edge threshold.
    """

    name = "kalshi_news_sniper"
    description = "AI news impact assessment for Kalshi prediction markets"

    def __init__(self, client, settings):
        super().__init__(client, settings)
        self._http = httpx.AsyncClient(timeout=15.0)
        self._anthropic_client = None
        self._seen_headlines: set[str] = set()
        self._markets_cache: list[Market] = []
        self._cache_updated: float = 0
        self._cache_ttl = 300  # 5 minutes
        self._min_edge = settings.news_min_edge
        self._feed_urls = settings.news_feed_url_list
        self._kalshi_client: Optional[KalshiClient] = None

    def set_kalshi_client(self, kalshi_client: KalshiClient):
        """Inject the Kalshi client for market fetching."""
        self._kalshi_client = kalshi_client

    async def _init_claude(self):
        """Lazy-init the Anthropic client."""
        if self._anthropic_client is None:
            try:
                import anthropic
                self._anthropic_client = anthropic.AsyncAnthropic(
                    api_key=self.settings.anthropic_api_key
                )
                logger.info("Claude API client initialized for Kalshi news sniper")
            except Exception as e:
                logger.error(f"Failed to init Anthropic client: {e}")

    async def scan(self) -> list[TradeSignal]:
        """
        Scan for news-driven opportunities on Kalshi markets.
        """
        if not self._active:
            return []

        await self._init_claude()
        if not self._anthropic_client:
            return []

        if not self._kalshi_client:
            logger.warning("No Kalshi client set — cannot fetch markets")
            return []

        # Refresh Kalshi market cache if stale
        await self._refresh_markets()

        # Fetch new headlines
        headlines = await self._fetch_headlines()
        new_headlines = self._filter_new(headlines)

        if not new_headlines:
            return []

        logger.info(f"[Kalshi] Processing {len(new_headlines)} new headlines")

        signals = []
        for headline in new_headlines:
            relevant_markets = self._match_markets(headline)

            for market in relevant_markets[:3]:
                signal = await self._evaluate_headline(headline, market)
                if signal:
                    signals.append(signal)
                    self._signals_generated += 1

                await asyncio.sleep(0.5)

        signals.sort(key=lambda s: abs(s.edge), reverse=True)
        return signals

    async def evaluate(self, market: Market) -> Optional[TradeSignal]:
        """Evaluate a single market (not headline-driven)."""
        return None

    async def _evaluate_headline(
        self, headline: dict, market: Market
    ) -> Optional[TradeSignal]:
        """Use Claude to assess headline impact on a Kalshi market."""
        try:
            prompt = ASSESSMENT_PROMPT.format(
                headline=headline.get("title", ""),
                summary=headline.get("summary", "")[:500],
                source=headline.get("source", "unknown"),
                published=headline.get("published", "just now"),
                question=market.question,
                market_price=market.yes_price,
            )

            response = await self._anthropic_client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=200,
                messages=[{"role": "user", "content": prompt}],
            )

            text = response.content[0].text.strip()
            assessment = self._parse_assessment(text)
            if not assessment or assessment.get("irrelevant"):
                return None

            model_prob = assessment["probability"]
            confidence = assessment["confidence"]
            direction = assessment["direction"]

            if direction == "BUY_YES":
                edge = model_prob - market.yes_price
                token_id = market.yes_token_id
                side = Side.BUY
                market_price = market.yes_price
            elif direction == "BUY_NO":
                edge = (1 - model_prob) - market.no_price
                token_id = market.no_token_id
                side = Side.BUY
                market_price = market.no_price
            else:
                return None

            if abs(edge) < self._min_edge:
                return None

            return TradeSignal(
                strategy=self.name,
                market_id=market.condition_id,
                token_id=token_id,
                side=side,
                confidence=confidence,
                model_probability=model_prob,
                market_price=market_price,
                edge=edge,
                reasoning=(
                    f"[Kalshi/{headline.get('source', '?')}] "
                    f"{headline.get('title', '')[:80]} → "
                    f"{assessment.get('reasoning', '')}"
                ),
                platform="kalshi",
            )

        except Exception as e:
            logger.error(f"Kalshi assessment failed: {e}")
            return None

    def _parse_assessment(self, text: str) -> Optional[dict]:
        """Parse Claude's structured response."""
        if "IRRELEVANT" in text.upper():
            reasoning = ""
            for line in text.split("\n"):
                if line.startswith("REASONING:"):
                    reasoning = line.split(":", 1)[1].strip()
            return {"irrelevant": True, "reasoning": reasoning}

        result = {}
        for line in text.strip().split("\n"):
            line = line.strip()
            if line.startswith("PROBABILITY:"):
                try:
                    result["probability"] = float(line.split(":", 1)[1].strip())
                except ValueError:
                    return None
            elif line.startswith("CONFIDENCE:"):
                try:
                    result["confidence"] = float(line.split(":", 1)[1].strip())
                except ValueError:
                    return None
            elif line.startswith("DIRECTION:"):
                result["direction"] = line.split(":", 1)[1].strip()
            elif line.startswith("REASONING:"):
                result["reasoning"] = line.split(":", 1)[1].strip()

        required = ["probability", "confidence", "direction"]
        if not all(k in result for k in required):
            return None

        if not (0.0 <= result["probability"] <= 1.0):
            return None
        if not (0.0 <= result["confidence"] <= 1.0):
            return None
        if result["direction"] not in ("BUY_YES", "BUY_NO", "HOLD"):
            return None

        return result

    async def _refresh_markets(self):
        """Refresh the Kalshi active markets cache."""
        if time.time() - self._cache_updated < self._cache_ttl:
            return

        self._markets_cache = await self._kalshi_client.get_active_markets(limit=200)
        self._cache_updated = time.time()
        logger.info(f"[Kalshi] Refreshed market cache: {len(self._markets_cache)} markets")

    async def _fetch_headlines(self) -> list[dict]:
        """Fetch latest headlines from configured RSS feeds."""
        all_headlines = []
        for url in self._feed_urls:
            try:
                resp = await self._http.get(url)
                feed = feedparser.parse(resp.text)
                for entry in feed.entries[:10]:
                    all_headlines.append({
                        "title": entry.get("title", ""),
                        "summary": entry.get("summary", ""),
                        "link": entry.get("link", ""),
                        "published": entry.get("published", ""),
                        "source": feed.feed.get("title", url),
                        "hash": hashlib.md5(
                            entry.get("title", "").encode()
                        ).hexdigest(),
                    })
            except Exception as e:
                logger.debug(f"Feed fetch failed ({url}): {e}")
                continue
        return all_headlines

    def _filter_new(self, headlines: list[dict]) -> list[dict]:
        """Filter out already-processed headlines."""
        new = []
        for h in headlines:
            h_hash = h.get("hash", "")
            if h_hash and h_hash not in self._seen_headlines:
                self._seen_headlines.add(h_hash)
                new.append(h)

        if len(self._seen_headlines) > 1000:
            self._seen_headlines = set(list(self._seen_headlines)[-500:])

        return new

    def _match_markets(self, headline: dict) -> list[Market]:
        """Find Kalshi markets potentially affected by a headline."""
        title_words = set(headline.get("title", "").lower().split())
        stop_words = {
            "the", "a", "an", "is", "are", "was", "were", "be", "been",
            "has", "have", "had", "do", "does", "did", "will", "would",
            "could", "should", "may", "might", "shall", "can", "to",
            "of", "in", "for", "on", "with", "at", "by", "from", "as",
            "into", "through", "during", "before", "after", "above",
            "below", "between", "out", "off", "over", "under", "again",
            "further", "then", "once", "and", "but", "or", "nor", "not",
            "so", "than", "too", "very", "just", "about", "up", "its",
            "that", "this", "these", "those", "it", "he", "she", "they",
            "we", "you", "who", "which", "what", "when", "where", "how",
        }
        title_words -= stop_words

        scored = []
        for market in self._markets_cache:
            question_words = set(market.question.lower().split()) - stop_words
            # Also check description for Kalshi (often more descriptive)
            if market.description:
                question_words |= set(market.description.lower().split()) - stop_words
            overlap = title_words & question_words
            if len(overlap) >= 2:
                scored.append((len(overlap), market))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [m for _, m in scored[:5]]

    async def cleanup(self):
        """Clean up resources."""
        await self._http.aclose()
