"""
ChronosHeadline — enhanced headline model with timezone and regional metadata.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
import hashlib
import time


@dataclass
class ChronosHeadline:
    """
    A headline with full Chronos metadata for timezone arbitrage.
    Extends the base Headline with region, timezone offset, and tier scores.
    """
    title: str
    summary: str = ""
    source: str = ""
    url: str = ""
    published_at: Optional[datetime] = None
    fetched_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # Regional metadata
    region: str = ""  # JP, AU, ME, EU, US
    timezone_offset: int = 0  # Hours ahead of US Eastern

    # Deduplication
    url_hash: str = ""
    content_hash: str = ""

    # NLP pipeline tracking
    tier1_score: Optional[float] = None
    tier1_processed: bool = False
    tier2_processed: bool = False
    cluster_id: Optional[str] = None

    # Source type
    is_twitter: bool = False
    twitter_user: str = ""
    is_breaking: bool = False

    def __post_init__(self):
        if not self.url_hash and self.url:
            self.url_hash = hashlib.sha256(self.url.encode()).hexdigest()[:16]
        if not self.content_hash:
            content = f"{self.title}:{self.summary[:200]}"
            self.content_hash = hashlib.sha256(content.encode()).hexdigest()[:16]
        # Detect breaking news markers
        if not self.is_breaking:
            breaking_markers = ["BREAKING", "JUST IN", "URGENT", "FLASH", "ALERT"]
            title_upper = self.title.upper()
            self.is_breaking = any(marker in title_upper for marker in breaking_markers)

    @property
    def age_seconds(self) -> float:
        """Seconds since headline was fetched."""
        now = datetime.now(timezone.utc)
        return (now - self.fetched_at).total_seconds()

    @property
    def is_stale(self) -> bool:
        """Headlines older than 30 minutes are considered stale."""
        return self.age_seconds > 1800

    @property
    def priority_score(self) -> float:
        """
        Priority for processing. Higher = more urgent.
        Breaking news + high timezone offset = highest priority.
        """
        score = 0.0
        # Timezone advantage (0-16 hours ahead)
        score += self.timezone_offset * 0.5
        # Breaking news bonus
        if self.is_breaking:
            score += 10.0
        # Twitter bonus (fastest)
        if self.is_twitter:
            score += 5.0
        # Freshness (decays over 10 minutes)
        freshness = max(0, 1.0 - (self.age_seconds / 600))
        score += freshness * 3.0
        return score

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "title": self.title,
            "summary": self.summary,
            "source": self.source,
            "url": self.url,
            "published_at": self.published_at.isoformat() if self.published_at else None,
            "fetched_at": self.fetched_at.isoformat(),
            "region": self.region,
            "timezone_offset": self.timezone_offset,
            "url_hash": self.url_hash,
            "content_hash": self.content_hash,
            "tier1_score": self.tier1_score,
            "is_twitter": self.is_twitter,
            "is_breaking": self.is_breaking,
            "cluster_id": self.cluster_id,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ChronosHeadline":
        """Create from dictionary."""
        published_at = None
        if data.get("published_at"):
            published_at = datetime.fromisoformat(data["published_at"])
        fetched_at = datetime.now(timezone.utc)
        if data.get("fetched_at"):
            fetched_at = datetime.fromisoformat(data["fetched_at"])

        return cls(
            title=data.get("title", ""),
            summary=data.get("summary", ""),
            source=data.get("source", ""),
            url=data.get("url", ""),
            published_at=published_at,
            fetched_at=fetched_at,
            region=data.get("region", ""),
            timezone_offset=data.get("timezone_offset", 0),
            url_hash=data.get("url_hash", ""),
            content_hash=data.get("content_hash", ""),
            tier1_score=data.get("tier1_score"),
            is_twitter=data.get("is_twitter", False),
            is_breaking=data.get("is_breaking", False),
            cluster_id=data.get("cluster_id"),
        )

    def __repr__(self) -> str:
        breaking = " [BREAKING]" if self.is_breaking else ""
        return f"<Headline [{self.region}] {self.source}: {self.title[:50]}...{breaking}>"
