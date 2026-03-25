"""
Regional feed configuration — timezone-prioritized news sources.

Feeds are organized by region with timezone offsets from US Eastern.
Higher offset = earlier access to market-moving information.
"""

from dataclasses import dataclass
from typing import Optional


@dataclass
class FeedConfig:
    """Configuration for a single news feed."""
    url: str
    source_name: str
    region: str
    timezone_offset: int  # Hours ahead of US Eastern
    refresh_seconds: int = 15
    priority: int = 1  # 1=highest, 3=lowest
    requires_auth: bool = False
    feed_type: str = "rss"  # "rss", "api", "twitter"


# Japan region (+14hrs ahead of US Eastern)
JAPAN_FEEDS = [
    FeedConfig(
        url="https://www3.nhk.or.jp/rss/news/cat0.xml",
        source_name="NHK World",
        region="JP",
        timezone_offset=14,
        refresh_seconds=15,
        priority=1,
    ),
    FeedConfig(
        url="https://www.japantimes.co.jp/feed/",
        source_name="Japan Times",
        region="JP",
        timezone_offset=14,
        refresh_seconds=20,
        priority=2,
    ),
    FeedConfig(
        url="https://asia.nikkei.com/rss/feed/nar",
        source_name="Nikkei Asia",
        region="JP",
        timezone_offset=14,
        refresh_seconds=15,
        priority=1,
    ),
    FeedConfig(
        url="https://english.kyodonews.net/rss/all.xml",
        source_name="Kyodo News",
        region="JP",
        timezone_offset=14,
        refresh_seconds=20,
        priority=2,
    ),
]

# Australia region (+15-16hrs ahead of US Eastern)
AUSTRALIA_FEEDS = [
    FeedConfig(
        url="https://www.abc.net.au/news/feed/2942460/rss.xml",
        source_name="ABC Australia",
        region="AU",
        timezone_offset=15,
        refresh_seconds=20,
        priority=1,
    ),
    FeedConfig(
        url="https://www.smh.com.au/rss/feed.xml",
        source_name="Sydney Morning Herald",
        region="AU",
        timezone_offset=15,
        refresh_seconds=25,
        priority=2,
    ),
    FeedConfig(
        url="https://www.afr.com/rss",
        source_name="Australian Financial Review",
        region="AU",
        timezone_offset=15,
        refresh_seconds=20,
        priority=1,
    ),
]

# Middle East region (+8-9hrs ahead of US Eastern)
MIDDLE_EAST_FEEDS = [
    FeedConfig(
        url="https://www.aljazeera.com/xml/rss/all.xml",
        source_name="Al Jazeera",
        region="ME",
        timezone_offset=8,
        refresh_seconds=15,
        priority=1,
    ),
    FeedConfig(
        url="https://www.reuters.com/arc/outboundfeeds/v3/all/news/",
        source_name="Reuters ME",
        region="ME",
        timezone_offset=8,
        refresh_seconds=15,
        priority=1,
    ),
    FeedConfig(
        url="https://www.arabnews.com/rss.xml",
        source_name="Arab News",
        region="ME",
        timezone_offset=8,
        refresh_seconds=25,
        priority=2,
    ),
]

# Europe region (+5-7hrs ahead of US Eastern)
EUROPE_FEEDS = [
    FeedConfig(
        url="https://feeds.bbci.co.uk/news/world/rss.xml",
        source_name="BBC World",
        region="EU",
        timezone_offset=5,
        refresh_seconds=15,
        priority=1,
    ),
    FeedConfig(
        url="https://www.ft.com/?format=rss",
        source_name="Financial Times",
        region="EU",
        timezone_offset=5,
        refresh_seconds=15,
        priority=1,
    ),
    FeedConfig(
        url="https://feeds.reuters.com/reuters/worldNews",
        source_name="Reuters World",
        region="EU",
        timezone_offset=5,
        refresh_seconds=15,
        priority=1,
    ),
    FeedConfig(
        url="https://www.theguardian.com/world/rss",
        source_name="The Guardian",
        region="EU",
        timezone_offset=5,
        refresh_seconds=20,
        priority=2,
    ),
    FeedConfig(
        url="https://www.spiegel.de/international/index.rss",
        source_name="Der Spiegel",
        region="EU",
        timezone_offset=6,
        refresh_seconds=25,
        priority=2,
    ),
]

# US feeds (baseline, 0 offset)
US_FEEDS = [
    FeedConfig(
        url="https://feeds.reuters.com/reuters/topNews",
        source_name="Reuters Top",
        region="US",
        timezone_offset=0,
        refresh_seconds=15,
        priority=1,
    ),
    FeedConfig(
        url="https://feeds.reuters.com/reuters/businessNews",
        source_name="Reuters Business",
        region="US",
        timezone_offset=0,
        refresh_seconds=15,
        priority=1,
    ),
    FeedConfig(
        url="https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml",
        source_name="NYT",
        region="US",
        timezone_offset=0,
        refresh_seconds=20,
        priority=2,
    ),
    FeedConfig(
        url="https://feeds.a]p.org/apf-topnews",
        source_name="AP News",
        region="US",
        timezone_offset=0,
        refresh_seconds=15,
        priority=1,
    ),
]

# Twitter/X accounts to track (via filtered stream)
TWITTER_ACCOUNTS = [
    # Wire services
    {"handle": "Reuters", "priority": 1, "category": "wire"},
    {"handle": "AP", "priority": 1, "category": "wire"},
    {"handle": "AFP", "priority": 1, "category": "wire"},
    # Broadcast
    {"handle": "BBCBreaking", "priority": 1, "category": "broadcast"},
    {"handle": "AJEnglish", "priority": 1, "category": "broadcast"},
    {"handle": "NHKWorld", "priority": 2, "category": "broadcast"},
    # Financial
    {"handle": "business", "priority": 1, "category": "financial"},
    {"handle": "markets", "priority": 1, "category": "financial"},
    {"handle": "WSJ", "priority": 2, "category": "financial"},
    # Central banks
    {"handle": "federalreserve", "priority": 1, "category": "central_bank"},
    {"handle": "ecaboretvo", "priority": 1, "category": "central_bank"},
    {"handle": "bankofengland", "priority": 2, "category": "central_bank"},
]

# Keywords for Twitter filtered stream
TWITTER_KEYWORDS = [
    "BREAKING",
    "JUST IN",
    "OFFICIAL",
    "CONFIRMED",
    "URGENT",
    "FLASH",
    "DEVELOPING",
]

# All feeds by region
ALL_FEEDS = {
    "JP": JAPAN_FEEDS,
    "AU": AUSTRALIA_FEEDS,
    "ME": MIDDLE_EAST_FEEDS,
    "EU": EUROPE_FEEDS,
    "US": US_FEEDS,
}


def get_all_feeds() -> list[FeedConfig]:
    """Get all configured feeds across all regions."""
    feeds = []
    for region_feeds in ALL_FEEDS.values():
        feeds.extend(region_feeds)
    return feeds


def get_feeds_by_region(region: str) -> list[FeedConfig]:
    """Get feeds for a specific region."""
    return ALL_FEEDS.get(region.upper(), [])


def get_priority_feeds() -> list[FeedConfig]:
    """Get only priority 1 (highest priority) feeds."""
    return [f for f in get_all_feeds() if f.priority == 1]
