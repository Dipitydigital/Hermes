"""
Twitter/X client — real-time filtered stream for breaking news.
Uses Twitter API v2 filtered stream endpoint.
"""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional, Callable, Awaitable
import json

import httpx

from chronos.feeds.headline import ChronosHeadline
from chronos.feeds.regional_config import TWITTER_ACCOUNTS, TWITTER_KEYWORDS

logger = logging.getLogger("chronos.twitter")


class TwitterStreamClient:
    """
    Twitter API v2 filtered stream client for real-time breaking news.
    Connects to the filtered stream and emits ChronosHeadline objects.
    """

    STREAM_URL = "https://api.twitter.com/2/tweets/search/stream"
    RULES_URL = "https://api.twitter.com/2/tweets/search/stream/rules"

    def __init__(
        self,
        bearer_token: str,
        on_headline: Optional[Callable[[ChronosHeadline], Awaitable[None]]] = None,
    ):
        self.bearer_token = bearer_token
        self.on_headline = on_headline
        self._http: Optional[httpx.AsyncClient] = None
        self._running = False
        self._reconnect_delay = 1  # Exponential backoff

    @property
    def headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.bearer_token}",
            "Content-Type": "application/json",
        }

    async def setup_rules(self) -> bool:
        """Configure filtered stream rules for breaking news accounts."""
        if not self.bearer_token:
            logger.warning("Twitter bearer token not configured")
            return False

        self._http = httpx.AsyncClient(timeout=30.0)

        try:
            # Get existing rules
            resp = await self._http.get(self.RULES_URL, headers=self.headers)
            if resp.status_code != 200:
                logger.error(f"Failed to get Twitter rules: {resp.status_code}")
                return False

            data = resp.json()
            existing_rules = data.get("data", [])

            # Delete existing rules if any
            if existing_rules:
                rule_ids = [r["id"] for r in existing_rules]
                delete_payload = {"delete": {"ids": rule_ids}}
                resp = await self._http.post(
                    self.RULES_URL,
                    headers=self.headers,
                    json=delete_payload,
                )
                if resp.status_code != 200:
                    logger.warning(f"Failed to delete old rules: {resp.status_code}")

            # Build new rules
            rules = self._build_rules()
            if not rules:
                logger.warning("No Twitter rules to add")
                return False

            # Add new rules
            add_payload = {"add": rules}
            resp = await self._http.post(
                self.RULES_URL,
                headers=self.headers,
                json=add_payload,
            )

            if resp.status_code == 201:
                logger.info(f"Twitter stream rules configured: {len(rules)} rules")
                return True
            else:
                logger.error(f"Failed to add Twitter rules: {resp.text}")
                return False

        except Exception as e:
            logger.error(f"Twitter rule setup error: {e}")
            return False

    def _build_rules(self) -> list[dict]:
        """Build filtered stream rules from config."""
        rules = []

        # Rule 1: Priority accounts with breaking keywords
        priority_handles = [
            a["handle"] for a in TWITTER_ACCOUNTS if a["priority"] == 1
        ]
        if priority_handles:
            handles_query = " OR ".join([f"from:{h}" for h in priority_handles[:5]])
            keywords_query = " OR ".join(TWITTER_KEYWORDS)
            rule_value = f"({handles_query}) ({keywords_query}) -is:retweet"
            rules.append({"value": rule_value, "tag": "priority_breaking"})

        # Rule 2: Wire services (always capture)
        wire_handles = [
            a["handle"] for a in TWITTER_ACCOUNTS if a["category"] == "wire"
        ]
        if wire_handles:
            handles_query = " OR ".join([f"from:{h}" for h in wire_handles])
            rules.append({
                "value": f"({handles_query}) -is:retweet",
                "tag": "wire_services",
            })

        # Rule 3: Central banks (always capture)
        cb_handles = [
            a["handle"] for a in TWITTER_ACCOUNTS if a["category"] == "central_bank"
        ]
        if cb_handles:
            handles_query = " OR ".join([f"from:{h}" for h in cb_handles])
            rules.append({
                "value": f"({handles_query}) -is:retweet",
                "tag": "central_banks",
            })

        return rules

    async def start_stream(self):
        """Start the filtered stream connection."""
        if not self.bearer_token:
            logger.warning("Twitter stream disabled: no bearer token")
            return

        self._running = True
        logger.info("Starting Twitter filtered stream...")

        while self._running:
            try:
                await self._connect_stream()
            except Exception as e:
                logger.error(f"Twitter stream error: {e}")
                if self._running:
                    await asyncio.sleep(self._reconnect_delay)
                    self._reconnect_delay = min(self._reconnect_delay * 2, 300)

    async def _connect_stream(self):
        """Connect to the filtered stream endpoint."""
        params = {
            "tweet.fields": "created_at,author_id,text",
            "user.fields": "username",
            "expansions": "author_id",
        }

        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream(
                "GET",
                self.STREAM_URL,
                headers=self.headers,
                params=params,
            ) as response:
                if response.status_code != 200:
                    logger.error(f"Twitter stream connect failed: {response.status_code}")
                    return

                logger.info("Twitter stream connected")
                self._reconnect_delay = 1  # Reset backoff on success

                async for line in response.aiter_lines():
                    if not self._running:
                        break
                    if line:
                        await self._process_tweet(line)

    async def _process_tweet(self, line: str):
        """Process a tweet from the stream."""
        try:
            data = json.loads(line)
            tweet = data.get("data", {})
            includes = data.get("includes", {})

            if not tweet:
                return

            # Extract author username
            author_id = tweet.get("author_id")
            username = ""
            for user in includes.get("users", []):
                if user.get("id") == author_id:
                    username = user.get("username", "")
                    break

            # Create headline
            headline = ChronosHeadline(
                title=tweet.get("text", ""),
                source=f"Twitter/@{username}",
                url=f"https://twitter.com/{username}/status/{tweet.get('id', '')}",
                region="US",  # Twitter is global, default to US
                timezone_offset=0,
                is_twitter=True,
                twitter_user=username,
            )

            # Check for breaking markers
            if headline.is_breaking:
                logger.info(f"Breaking tweet from @{username}: {headline.title[:80]}")

            # Emit to callback
            if self.on_headline:
                await self.on_headline(headline)

        except json.JSONDecodeError:
            pass  # Heartbeat or invalid JSON
        except Exception as e:
            logger.debug(f"Tweet processing error: {e}")

    async def stop(self):
        """Stop the stream."""
        self._running = False
        if self._http:
            await self._http.aclose()
        logger.info("Twitter stream stopped")

    async def test_connection(self) -> bool:
        """Test Twitter API connectivity."""
        if not self.bearer_token:
            return False

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    self.RULES_URL,
                    headers=self.headers,
                )
                return resp.status_code == 200
        except Exception:
            return False
