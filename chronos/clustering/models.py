"""
EventCluster — represents a cluster of related headlines about the same event.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
import uuid


@dataclass
class EventCluster:
    """
    A cluster of related headlines reporting on the same event.
    Used to aggregate multiple sources and calculate convergence confidence.
    """
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    first_seen: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_updated: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # Core content
    headline: str = ""  # Representative headline (first or most descriptive)
    summary: str = ""   # Aggregated summary

    # Source tracking
    source_count: int = 0
    sources: list[str] = field(default_factory=list)  # List of source names
    regions: list[str] = field(default_factory=list)  # Regions reporting (JP, AU, etc.)
    headline_ids: list[str] = field(default_factory=list)  # URL hashes of member headlines

    # Analysis
    convergence_score: float = 0.0  # How well sources agree (0-1)
    entities: list[str] = field(default_factory=list)  # Extracted entities
    keywords: list[str] = field(default_factory=list)  # Key terms

    # NLP pipeline status
    tier2_processed: bool = False
    tier3_processed: bool = False
    escalated: bool = False  # Passed to Tier 3 for trade signal generation

    # Classification results (filled by Tier 2)
    event_type: Optional[str] = None
    outcome_status: Optional[str] = None
    confidence: Optional[float] = None
    binary_outcome: Optional[str] = None  # YES/NO
    temporal_urgency: Optional[str] = None

    # Trade signal (filled by Tier 3)
    signal_generated: bool = False
    market_ticker: Optional[str] = None

    @property
    def age_seconds(self) -> float:
        """Seconds since first seen."""
        now = datetime.now(timezone.utc)
        return (now - self.first_seen).total_seconds()

    @property
    def is_stale(self) -> bool:
        """Clusters older than 2 hours are stale."""
        return self.age_seconds > 7200

    @property
    def region_count(self) -> int:
        """Number of unique regions reporting."""
        return len(set(self.regions))

    @property
    def is_multi_region(self) -> bool:
        """Multiple regions reporting (higher confidence)."""
        return self.region_count >= 2

    @property
    def is_valid_cluster(self) -> bool:
        """Meets minimum requirements for a valid cluster."""
        return self.source_count >= 2

    def add_headline(self, headline_id: str, source: str, region: str):
        """Add a headline to this cluster."""
        if headline_id not in self.headline_ids:
            self.headline_ids.append(headline_id)
            self.source_count = len(self.headline_ids)
        if source not in self.sources:
            self.sources.append(source)
        if region and region not in self.regions:
            self.regions.append(region)
        self.last_updated = datetime.now(timezone.utc)
        self._update_convergence_score()

    def _update_convergence_score(self):
        """Calculate convergence score based on sources and regions."""
        # Base score from source count (diminishing returns)
        source_score = min(1.0, self.source_count / 5)
        # Region diversity bonus
        region_score = min(1.0, self.region_count / 3)
        # Combined score
        self.convergence_score = (source_score * 0.6) + (region_score * 0.4)

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "id": self.id,
            "first_seen": self.first_seen.isoformat(),
            "last_updated": self.last_updated.isoformat(),
            "headline": self.headline,
            "summary": self.summary,
            "source_count": self.source_count,
            "sources": self.sources,
            "regions": self.regions,
            "headline_ids": self.headline_ids,
            "convergence_score": self.convergence_score,
            "entities": self.entities,
            "keywords": self.keywords,
            "tier2_processed": self.tier2_processed,
            "tier3_processed": self.tier3_processed,
            "escalated": self.escalated,
            "event_type": self.event_type,
            "outcome_status": self.outcome_status,
            "confidence": self.confidence,
            "binary_outcome": self.binary_outcome,
            "temporal_urgency": self.temporal_urgency,
            "signal_generated": self.signal_generated,
            "market_ticker": self.market_ticker,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "EventCluster":
        """Create from dictionary."""
        cluster = cls(
            id=data.get("id", str(uuid.uuid4())),
            headline=data.get("headline", ""),
            summary=data.get("summary", ""),
            source_count=data.get("source_count", 0),
            sources=data.get("sources", []),
            regions=data.get("regions", []),
            headline_ids=data.get("headline_ids", []),
            convergence_score=data.get("convergence_score", 0.0),
            entities=data.get("entities", []),
            keywords=data.get("keywords", []),
            tier2_processed=data.get("tier2_processed", False),
            tier3_processed=data.get("tier3_processed", False),
            escalated=data.get("escalated", False),
            event_type=data.get("event_type"),
            outcome_status=data.get("outcome_status"),
            confidence=data.get("confidence"),
            binary_outcome=data.get("binary_outcome"),
            temporal_urgency=data.get("temporal_urgency"),
            signal_generated=data.get("signal_generated", False),
            market_ticker=data.get("market_ticker"),
        )
        if data.get("first_seen"):
            cluster.first_seen = datetime.fromisoformat(data["first_seen"])
        if data.get("last_updated"):
            cluster.last_updated = datetime.fromisoformat(data["last_updated"])
        return cluster

    def __repr__(self) -> str:
        status = "ESCALATED" if self.escalated else f"{self.source_count} sources"
        return f"<Cluster {self.id[:8]} [{status}] {self.headline[:40]}...>"
