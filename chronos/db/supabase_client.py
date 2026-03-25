"""
SupabaseClient — PostgreSQL database client for Chronos.

Handles all database operations:
- Raw article storage
- Event clusters
- Signal classifications
- Portfolio snapshots
- Phase transitions
"""

import logging
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

from chronos.config import load_chronos_settings
from chronos.feeds.headline import ChronosHeadline
from chronos.clustering.models import EventCluster
from chronos.nlp.signals import ChronosSignal

logger = logging.getLogger("chronos.db")

try:
    from supabase import create_client, Client
    SUPABASE_AVAILABLE = True
except ImportError:
    SUPABASE_AVAILABLE = False
    logger.warning("supabase-py not installed. Database features disabled.")


class SupabaseClient:
    """
    Supabase (PostgreSQL) client for Chronos data persistence.

    Tables:
    - raw_articles: Incoming headlines with Tier 1 scores
    - event_clusters: Clustered events with classification
    - signal_classifications: Tier 2/3 classification results
    - portfolio_snapshots: Periodic portfolio state
    - phase_transitions: Phase change history
    """

    def __init__(self, settings=None):
        self.settings = settings or load_chronos_settings()
        self._client: Optional["Client"] = None
        self._initialized = False

    async def connect(self) -> bool:
        """Initialize Supabase connection."""
        if not SUPABASE_AVAILABLE:
            logger.error("supabase-py not available")
            return False

        if not self.settings.supabase_url or not self.settings.supabase_key:
            logger.warning("Supabase credentials not configured")
            return False

        try:
            self._client = create_client(
                self.settings.supabase_url,
                self.settings.supabase_key,
            )
            self._initialized = True
            logger.info("Supabase connected")
            return True
        except Exception as e:
            logger.error(f"Supabase connection failed: {e}")
            return False

    async def test_connection(self) -> bool:
        """Test database connectivity."""
        if not await self.connect():
            return False

        try:
            # Try a simple query
            result = self._client.table("raw_articles").select("id").limit(1).execute()
            logger.info("Supabase connection test successful")
            return True
        except Exception as e:
            logger.error(f"Supabase test failed: {e}")
            return False

    # =========================================================================
    # Raw Articles
    # =========================================================================

    async def insert_article(self, headline: ChronosHeadline) -> Optional[int]:
        """Insert a raw article."""
        if not self._initialized:
            return None

        try:
            data = {
                "url_hash": headline.url_hash,
                "url": headline.url,
                "title": headline.title,
                "summary": headline.summary,
                "source": headline.source,
                "region": headline.region,
                "published_at": headline.published_at.isoformat() if headline.published_at else None,
                "tier1_score": headline.tier1_score,
                "processed": headline.tier1_processed,
            }

            result = self._client.table("raw_articles").insert(data).execute()

            if result.data:
                return result.data[0].get("id")
            return None

        except Exception as e:
            # Likely duplicate URL
            logger.debug(f"Article insert failed (duplicate?): {e}")
            return None

    async def get_recent_articles(
        self,
        region: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict]:
        """Get recent articles, optionally filtered by region."""
        if not self._initialized:
            return []

        try:
            query = self._client.table("raw_articles").select("*").order(
                "fetched_at", desc=True
            ).limit(limit)

            if region:
                query = query.eq("region", region)

            result = query.execute()
            return result.data or []

        except Exception as e:
            logger.error(f"Get articles failed: {e}")
            return []

    # =========================================================================
    # Event Clusters
    # =========================================================================

    async def insert_cluster(self, cluster: EventCluster) -> bool:
        """Insert or update an event cluster."""
        if not self._initialized:
            return False

        try:
            data = {
                "id": cluster.id,
                "first_seen": cluster.first_seen.isoformat(),
                "headline": cluster.headline,
                "source_count": cluster.source_count,
                "regions": cluster.regions,
                "convergence_score": cluster.convergence_score,
                "entities": cluster.entities,
                "escalated": cluster.escalated,
            }

            self._client.table("event_clusters").upsert(data).execute()
            return True

        except Exception as e:
            logger.error(f"Cluster insert failed: {e}")
            return False

    async def get_cluster(self, cluster_id: str) -> Optional[Dict]:
        """Get a cluster by ID."""
        if not self._initialized:
            return None

        try:
            result = self._client.table("event_clusters").select("*").eq(
                "id", cluster_id
            ).execute()

            if result.data:
                return result.data[0]
            return None

        except Exception as e:
            logger.error(f"Get cluster failed: {e}")
            return None

    async def get_recent_clusters(
        self,
        escalated_only: bool = False,
        limit: int = 20,
    ) -> List[Dict]:
        """Get recent clusters."""
        if not self._initialized:
            return []

        try:
            query = self._client.table("event_clusters").select("*").order(
                "first_seen", desc=True
            ).limit(limit)

            if escalated_only:
                query = query.eq("escalated", True)

            result = query.execute()
            return result.data or []

        except Exception as e:
            logger.error(f"Get clusters failed: {e}")
            return []

    # =========================================================================
    # Signal Classifications
    # =========================================================================

    async def insert_classification(
        self,
        cluster_id: str,
        signal: ChronosSignal,
    ) -> Optional[int]:
        """Insert a signal classification."""
        if not self._initialized:
            return None

        try:
            data = {
                "cluster_id": cluster_id,
                "event_type": signal.event_type.value,
                "outcome_status": signal.outcome_status.value,
                "confidence": signal.nlp_confidence,
                "key_entities": signal.key_entities,
                "binary_outcome": signal.binary_outcome,
                "temporal_urgency": signal.temporal_urgency.value,
                "market_ticker": signal.market_id,
            }

            result = self._client.table("signal_classifications").insert(data).execute()

            if result.data:
                return result.data[0].get("id")
            return None

        except Exception as e:
            logger.error(f"Classification insert failed: {e}")
            return None

    async def get_recent_signals(self, limit: int = 50) -> List[Dict]:
        """Get recent signal classifications."""
        if not self._initialized:
            return []

        try:
            result = self._client.table("signal_classifications").select(
                "*, event_clusters(headline)"
            ).order("created_at", desc=True).limit(limit).execute()

            return result.data or []

        except Exception as e:
            logger.error(f"Get signals failed: {e}")
            return []

    # =========================================================================
    # Portfolio Snapshots
    # =========================================================================

    async def insert_snapshot(
        self,
        portfolio_value: float,
        phase: str,
        open_positions: int,
        daily_pnl: float,
    ) -> Optional[int]:
        """Insert a portfolio snapshot."""
        if not self._initialized:
            return None

        try:
            data = {
                "portfolio_value": portfolio_value,
                "phase": phase,
                "open_positions": open_positions,
                "daily_pnl": daily_pnl,
            }

            result = self._client.table("portfolio_snapshots").insert(data).execute()

            if result.data:
                return result.data[0].get("id")
            return None

        except Exception as e:
            logger.error(f"Snapshot insert failed: {e}")
            return None

    async def get_portfolio_history(
        self,
        hours: int = 24,
    ) -> List[Dict]:
        """Get portfolio snapshots for the last N hours."""
        if not self._initialized:
            return []

        try:
            from datetime import timedelta
            cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)

            result = self._client.table("portfolio_snapshots").select("*").gte(
                "snapshot_at", cutoff.isoformat()
            ).order("snapshot_at", desc=False).execute()

            return result.data or []

        except Exception as e:
            logger.error(f"Get portfolio history failed: {e}")
            return []

    # =========================================================================
    # Phase Transitions
    # =========================================================================

    async def insert_transition(
        self,
        from_phase: str,
        to_phase: str,
        bankroll: float,
        reason: str,
    ) -> Optional[int]:
        """Insert a phase transition."""
        if not self._initialized:
            return None

        try:
            data = {
                "from_phase": from_phase,
                "to_phase": to_phase,
                "bankroll": bankroll,
                "reason": reason,
            }

            result = self._client.table("phase_transitions").insert(data).execute()

            if result.data:
                return result.data[0].get("id")
            return None

        except Exception as e:
            logger.error(f"Transition insert failed: {e}")
            return None

    async def get_transitions(self, limit: int = 20) -> List[Dict]:
        """Get phase transition history."""
        if not self._initialized:
            return []

        try:
            result = self._client.table("phase_transitions").select("*").order(
                "transitioned_at", desc=True
            ).limit(limit).execute()

            return result.data or []

        except Exception as e:
            logger.error(f"Get transitions failed: {e}")
            return []

    # =========================================================================
    # Utilities
    # =========================================================================

    async def get_stats(self) -> Dict[str, int]:
        """Get table counts for status display."""
        if not self._initialized:
            return {}

        stats = {}

        try:
            for table in ["raw_articles", "event_clusters", "signal_classifications",
                          "portfolio_snapshots", "phase_transitions"]:
                result = self._client.table(table).select("id", count="exact").execute()
                stats[table] = result.count or 0
        except Exception as e:
            logger.error(f"Get stats failed: {e}")

        return stats
