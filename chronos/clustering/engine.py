"""
EventClusterEngine — groups related headlines into event clusters.

The core of Chronos' multi-source correlation. When multiple independent
sources report the same event, confidence increases significantly.
"""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional, Callable, Awaitable
from collections import defaultdict

from chronos.feeds.headline import ChronosHeadline
from chronos.clustering.models import EventCluster
from chronos.clustering.deduplicator import HeadlineDeduplicator
from chronos.config import load_chronos_settings

logger = logging.getLogger("chronos.clustering")


class EventClusterEngine:
    """
    Groups related headlines into event clusters.

    When a new headline arrives:
    1. Check for exact/near duplicates
    2. If duplicate, add to existing cluster
    3. If new, check for similar headlines (potential cluster)
    4. If similar found, merge into cluster
    5. If truly novel, create new singleton cluster

    Clusters are escalated for NLP processing when they meet thresholds.
    """

    def __init__(
        self,
        settings=None,
        on_cluster_ready: Optional[Callable[[EventCluster], Awaitable[None]]] = None,
    ):
        self.settings = settings or load_chronos_settings()
        self.on_cluster_ready = on_cluster_ready

        # Deduplicator
        self._dedup = HeadlineDeduplicator(
            jaccard_threshold=self.settings.chronos_jaccard_threshold
        )

        # Active clusters (cluster_id -> EventCluster)
        self._clusters: dict[str, EventCluster] = {}

        # Headline to cluster mapping
        self._headline_to_cluster: dict[str, str] = {}

        # Time window for clustering (seconds)
        self._cluster_window = self.settings.chronos_cluster_window_seconds

        # Thresholds for escalation
        self._min_sources = self.settings.chronos_min_sources
        self._min_regions = self.settings.chronos_min_regions

        # Stats
        self._stats = defaultdict(int)

    async def process_headline(self, headline: ChronosHeadline) -> Optional[EventCluster]:
        """
        Process an incoming headline.

        Returns the cluster if it's ready for escalation, None otherwise.
        """
        self._stats["headlines_processed"] += 1

        # Check for duplicates
        is_dup, existing_cluster_id = self._dedup.is_duplicate(headline)

        if is_dup and existing_cluster_id:
            # Add to existing cluster
            cluster = self._clusters.get(existing_cluster_id)
            if cluster:
                cluster.add_headline(
                    headline.url_hash,
                    headline.source,
                    headline.region,
                )
                self._stats["duplicates_merged"] += 1
                return await self._check_escalation(cluster)
            return None

        # Find similar headlines for clustering
        similar = self._dedup.find_similar(headline, min_similarity=0.25)

        if similar:
            # Get the cluster of the most similar headline
            best_match_id, similarity = similar[0]
            cluster_id = self._dedup.get_cluster_id(
                ChronosHeadline(title="", content_hash=best_match_id)
            )

            if cluster_id and cluster_id in self._clusters:
                cluster = self._clusters[cluster_id]

                # Check if within time window
                if headline.age_seconds < self._cluster_window:
                    cluster.add_headline(
                        headline.url_hash,
                        headline.source,
                        headline.region,
                    )
                    self._dedup.add_headline(headline, cluster_id)
                    self._headline_to_cluster[headline.url_hash] = cluster_id
                    self._stats["headlines_clustered"] += 1
                    return await self._check_escalation(cluster)

        # Create new cluster
        cluster = EventCluster(
            headline=headline.title,
            summary=headline.summary,
        )
        cluster.add_headline(headline.url_hash, headline.source, headline.region)

        self._clusters[cluster.id] = cluster
        self._dedup.add_headline(headline, cluster.id)
        self._headline_to_cluster[headline.url_hash] = cluster.id
        self._stats["new_clusters"] += 1

        # Check if breaking news should be fast-tracked
        if headline.is_breaking:
            cluster.escalated = True
            self._stats["breaking_escalated"] += 1
            if self.on_cluster_ready:
                await self.on_cluster_ready(cluster)
            return cluster

        return None

    async def _check_escalation(self, cluster: EventCluster) -> Optional[EventCluster]:
        """
        Check if cluster is ready for escalation to NLP pipeline.
        """
        if cluster.escalated:
            return None  # Already escalated

        # Check thresholds
        should_escalate = (
            cluster.source_count >= self._min_sources
            or cluster.region_count >= self._min_regions
            or (cluster.source_count >= 2 and cluster.region_count >= 2)
        )

        if should_escalate:
            cluster.escalated = True
            self._stats["clusters_escalated"] += 1
            logger.info(
                f"Cluster escalated: {cluster.source_count} sources, "
                f"{cluster.region_count} regions - {cluster.headline[:60]}"
            )

            if self.on_cluster_ready:
                await self.on_cluster_ready(cluster)

            return cluster

        return None

    def get_cluster(self, cluster_id: str) -> Optional[EventCluster]:
        """Get a cluster by ID."""
        return self._clusters.get(cluster_id)

    def get_cluster_for_headline(self, headline_id: str) -> Optional[EventCluster]:
        """Get the cluster containing a headline."""
        cluster_id = self._headline_to_cluster.get(headline_id)
        if cluster_id:
            return self._clusters.get(cluster_id)
        return None

    def get_active_clusters(self, min_sources: int = 1) -> list[EventCluster]:
        """Get all active (non-stale) clusters meeting source threshold."""
        clusters = []
        for cluster in self._clusters.values():
            if not cluster.is_stale and cluster.source_count >= min_sources:
                clusters.append(cluster)
        return sorted(clusters, key=lambda c: c.convergence_score, reverse=True)

    def get_escalated_clusters(self) -> list[EventCluster]:
        """Get clusters that have been escalated but not yet processed."""
        return [
            c for c in self._clusters.values()
            if c.escalated and not c.tier2_processed
        ]

    def mark_processed(self, cluster_id: str, tier: int):
        """Mark a cluster as processed by a tier."""
        cluster = self._clusters.get(cluster_id)
        if cluster:
            if tier == 2:
                cluster.tier2_processed = True
            elif tier == 3:
                cluster.tier3_processed = True

    def cleanup_stale(self):
        """Remove stale clusters to prevent memory growth."""
        stale_ids = [
            cid for cid, c in self._clusters.items()
            if c.is_stale
        ]

        for cid in stale_ids:
            del self._clusters[cid]
            self._stats["clusters_cleaned"] += 1

        # Cleanup deduplicator
        self._dedup.cleanup()

        if stale_ids:
            logger.debug(f"Cleaned up {len(stale_ids)} stale clusters")

    def get_stats(self) -> dict:
        """Get clustering statistics."""
        stats = dict(self._stats)
        stats["active_clusters"] = len(self._clusters)
        stats["escalated_pending"] = len(self.get_escalated_clusters())
        stats.update(self._dedup.get_stats())
        return stats

    def get_velocity(self, window_seconds: int = 60) -> float:
        """
        Calculate headline velocity (headlines per minute).
        Used for circuit breaker velocity spike detection.
        """
        now = datetime.now(timezone.utc)
        count = 0

        for cluster in self._clusters.values():
            age = (now - cluster.last_updated).total_seconds()
            if age <= window_seconds:
                count += cluster.source_count

        return count * (60 / window_seconds)  # Normalize to per-minute
