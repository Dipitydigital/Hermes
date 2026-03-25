"""
ChronosFeedManager — timezone-prioritized feed aggregation.

Manages multiple regional RSS feeds and Twitter stream,
prioritizing by timezone offset for maximum information advantage.
"""

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Optional, Callable, Awaitable
from collections import defaultdict

import feedparser
import httpx

from chronos.feeds.headline import ChronosHeadline
from chronos.feeds.regional_config import (
    FeedConfig,
    get_all_feeds,
    get_priority_feeds,
    TWITTER_ACCOUNTS,
)
from chronos.feeds.twitter_client import TwitterStreamClient
from chronos.config import load_chronos_settings

logger = logging.getLogger("chronos.feeds")


class ChronosFeedManager:
    """
    Manages all Chronos news feeds with timezone-aware prioritization.

    Features:
    - Regional RSS feeds with configurable refresh rates
    - Twitter/X filtered stream for real-time breaking news
    - Deduplication by URL hash
    - Priority queue based on timezone offset
    """

    def __init__(
        self,
        settings=None,
        on_headline: Optional[Callable[[ChronosHeadline], Awaitable[None]]] = None,
    ):
        self.settings = settings or load_chronos_settings()
        self.on_headline = on_headline

        # HTTP client for RSS fetching
        self._http: Optional[httpx.AsyncClient] = None

        # Feed tracking
        self._feeds = get_all_feeds()
        self._last_fetch: dict[str, float] = {}  # URL -> timestamp
        self._seen_hashes: set[str] = set()  # URL hashes for dedup

        # Twitter client
        self._twitter: Optional[TwitterStreamClient] = None
        self._twitter_task: Optional[asyncio.Task] = None

        # Stats
        self._stats = defaultdict(int)
        self._running = False

    async def start(self):
        """Start the feed manager."""
        self._running = True
        self._http = httpx.AsyncClient(timeout=15.0)

        # Start Twitter stream if enabled
        if self.settings.twitter_enabled and self.settings.twitter_bearer_token:
            self._twitter = TwitterStreamClient(
                bearer_token=self.settings.twitter_bearer_token,
                on_headline=self._handle_headline,
            )
            await self._twitter.setup_rules()
            self._twitter_task = asyncio.create_task(self._twitter.start_stream())
            logger.info("Twitter stream started")

        logger.info(f"ChronosFeedManager started with {len(self._feeds)} feeds")

    async def stop(self):
        """Stop the feed manager."""
        self._running = False

        if self._twitter:
            await self._twitter.stop()
        if self._twitter_task:
            self._twitter_task.cancel()
            try:
                await self._twitter_task
            except asyncio.CancelledError:
                pass

        if self._http:
            await self._http.aclose()

        logger.info("ChronosFeedManager stopped")

    async def poll(self) -> list[ChronosHeadline]:
        """
        Poll all feeds that are due for refresh.
        Returns new headlines sorted by priority score.
        """
        now = time.time()
        headlines = []

        # Group feeds by refresh interval
        due_feeds = []
        for feed in self._feeds:
            last = self._last_fetch.get(feed.url, 0)
            if now - last >= feed.refresh_seconds:
                due_feeds.append(feed)

        if not due_feeds:
            return []

        # Fetch due feeds concurrently (limit concurrency)
        sem = asyncio.Semaphore(10)
        tasks = [self._fetch_feed(feed, sem) for feed in due_feeds]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        for feed, result in zip(due_feeds, results):
            self._last_fetch[feed.url] = now
            if isinstance(result, list):
                for h in result:
                    if h.url_hash not in self._seen_hashes:
                        self._seen_hashes.add(h.url_hash)
                        headlines.append(h)
                        self._stats[f"new_{feed.region}"] += 1

                        # Emit to callback
                        if self.on_headline:
                            await self.on_headline(h)

        # Keep seen set bounded
        if len(self._seen_hashes) > 10000:
            self._seen_hashes = set(list(self._seen_hashes)[-5000:])

        # Sort by priority (timezone offset + breaking + freshness)
        headlines.sort(key=lambda h: h.priority_score, reverse=True)

        if headlines:
            logger.info(
                f"Polled {len(due_feeds)} feeds, {len(headlines)} new headlines"
            )

        return headlines

    async def _fetch_feed(
        self,
        feed: FeedConfig,
        sem: asyncio.Semaphore,
    ) -> list[ChronosHeadline]:
        """Fetch and parse a single RSS feed."""
        async with sem:
            try:
                resp = await self._http.get(feed.url, follow_redirects=True)
                if resp.status_code != 200:
                    self._stats[f"error_{feed.region}"] += 1
                    return []

                parsed = feedparser.parse(resp.text)
                headlines = []

                for entry in parsed.entries[:20]:  # Max 20 per feed
                    published_at = None
                    if hasattr(entry, "published_parsed") and entry.published_parsed:
                        try:
                            published_at = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc)
                        except Exception:
                            pass

                    headline = ChronosHeadline(
                        title=entry.get("title", "").strip(),
                        summary=entry.get("summary", "").strip()[:500],
                        source=feed.source_name,
                        url=entry.get("link", ""),
                        published_at=published_at,
                        region=feed.region,
                        timezone_offset=feed.timezone_offset,
                    )

                    if headline.title:
                        headlines.append(headline)

                self._stats[f"fetched_{feed.region}"] += len(headlines)
                return headlines

            except Exception as e:
                logger.debug(f"Feed fetch failed ({feed.source_name}): {e}")
                self._stats[f"error_{feed.region}"] += 1
                return []

    async def _handle_headline(self, headline: ChronosHeadline):
        """Handle incoming headline from any source."""
        if headline.url_hash in self._seen_hashes:
            return

        self._seen_hashes.add(headline.url_hash)
        self._stats["twitter_headlines"] += 1

        if self.on_headline:
            await self.on_headline(headline)

    def get_stats(self) -> dict:
        """Get feed statistics."""
        return dict(self._stats)

    async def test_feeds(self) -> dict:
        """Test all feeds and return connectivity status."""
        results = {}
        self._http = httpx.AsyncClient(timeout=10.0)

        for feed in get_priority_feeds():
            try:
                resp = await self._http.get(feed.url, follow_redirects=True)
                results[feed.source_name] = {
                    "status": resp.status_code,
                    "ok": resp.status_code == 200,
                    "region": feed.region,
                }
            except Exception as e:
                results[feed.source_name] = {
                    "status": "error",
                    "ok": False,
                    "error": str(e),
                    "region": feed.region,
                }

        await self._http.aclose()

        # Summary
        ok_count = sum(1 for r in results.values() if r["ok"])
        logger.info(f"Feed test: {ok_count}/{len(results)} feeds OK")

        return results

    async def get_recent_headlines(
        self,
        region: Optional[str] = None,
        limit: int = 50,
        breaking_only: bool = False,
    ) -> list[ChronosHeadline]:
        """
        Fetch recent headlines, optionally filtered.
        Used for dashboard display and testing.
        """
        headlines = await self.poll()

        if region:
            headlines = [h for h in headlines if h.region == region]

        if breaking_only:
            headlines = [h for h in headlines if h.is_breaking]

        return headlines[:limit]
