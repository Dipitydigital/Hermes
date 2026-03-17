"""
News Feed Aggregator — multi-source headline ingestion for the News Sniper strategy.

Supported sources:
- RSS feeds (Reuters, NYT, AP, BBC, etc.)
- Polymarket's own market activity (new markets = news signals)

Future sources (Phase 2+):
- Twitter/X API for breaking news accounts
- NewsAPI.org for broader coverage
- Reddit /r/worldnews, /r/politics for sentiment
"""

import asyncio
import hashlib
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

import feedparser
import httpx

logger = logging.getLogger("hermes.feeds")

# Default RSS feeds — high-quality, fast-updating news sources
DEFAULT_FEEDS = [
    # Wire services (fastest)
    "https://feeds.reuters.com/reuters/topNews",
    "https://feeds.reuters.com/reuters/businessNews",
    "https://feeds.reuters.com/reuters/worldNews",
    # Major papers
    "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml",
    "https://rss.nytimes.com/services/xml/rss/nyt/Politics.xml",
    "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml",
    # BBC
    "https://feeds.bbci.co.uk/news/rss.xml",
    "https://feeds.bbci.co.uk/news/world/rss.xml",
    # AP
    "https://rsshub.app/apnews/topics/apf-topnews",
    # Tech
    "https://techcrunch.com/feed/",
    "https://www.theverge.com/rss/index.xml",
    # Crypto-specific
    "https://cointelegraph.com/rss",
    "https://www.coindesk.com/arc/outboundfeeds/rss/",
]


@dataclass
class Headline:
    """A processed news headline."""
    title: str
    summary: str = ""
    source: str = ""
    url: str = ""
    published: str = ""
    hash: str = ""
    fetched_at: float = field(default_factory=time.time)

    def __post_init__(self):
        if not self.hash:
            self.hash = hashlib.md5(self.title.encode()).hexdigest()


class NewsFeedAggregator:
    """
    Aggregates headlines from multiple RSS feeds.
    Deduplicates by headline hash and provides a stream of new items.
    """

    def __init__(self, feed_urls: Optional[list[str]] = None, poll_interval: int = 60):
        self.feed_urls = feed_urls or DEFAULT_FEEDS
        self.poll_interval = poll_interval
        self._http = httpx.AsyncClient(timeout=15.0)
        self._seen: set[str] = set()
        self._buffer: list[Headline] = []
        self._last_poll: float = 0

    async def fetch_new_headlines(self) -> list[Headline]:
        """
        Fetch all feeds and return only new (unseen) headlines.
        Rate-limited to poll_interval seconds between full fetches.
        """
        now = time.time()
        if now - self._last_poll < self.poll_interval:
            return []

        self._last_poll = now
        all_headlines = []

        # Fetch feeds concurrently (with semaphore to avoid hammering)
        sem = asyncio.Semaphore(5)
        tasks = [self._fetch_feed(url, sem) for url in self.feed_urls]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        for result in results:
            if isinstance(result, list):
                all_headlines.extend(result)

        # Deduplicate and filter new
        new_headlines = []
        for h in all_headlines:
            if h.hash not in self._seen:
                self._seen.add(h.hash)
                new_headlines.append(h)

        # Keep seen set bounded
        if len(self._seen) > 5000:
            self._seen = set(list(self._seen)[-2500:])

        if new_headlines:
            logger.info(
                f"Fetched {len(new_headlines)} new headlines "
                f"from {len(self.feed_urls)} feeds"
            )

        return new_headlines

    async def _fetch_feed(
        self, url: str, sem: asyncio.Semaphore
    ) -> list[Headline]:
        """Fetch and parse a single RSS feed."""
        async with sem:
            try:
                resp = await self._http.get(url, follow_redirects=True)
                feed = feedparser.parse(resp.text)

                headlines = []
                feed_title = feed.feed.get("title", url)

                for entry in feed.entries[:15]:
                    headlines.append(Headline(
                        title=entry.get("title", "").strip(),
                        summary=entry.get("summary", "").strip()[:500],
                        source=feed_title,
                        url=entry.get("link", ""),
                        published=entry.get("published", ""),
                    ))

                return headlines

            except Exception as e:
                logger.debug(f"Feed fetch failed ({url[:50]}): {e}")
                return []

    def get_headline_dicts(self, headlines: list[Headline]) -> list[dict]:
        """Convert headlines to dicts for the news sniper strategy."""
        return [
            {
                "title": h.title,
                "summary": h.summary,
                "source": h.source,
                "url": h.url,
                "published": h.published,
                "hash": h.hash,
            }
            for h in headlines
        ]

    async def cleanup(self):
        await self._http.aclose()
