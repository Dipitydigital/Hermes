"""
MarketIndex — unified market matching using entities and TF-IDF.

Combines entity extraction and TF-IDF similarity for robust
event-to-market matching.
"""

import logging
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass

from chronos.matching.entity_extractor import EntityExtractor
from chronos.matching.tfidf_matcher import TFIDFMatcher
from chronos.clustering.models import EventCluster

logger = logging.getLogger("chronos.matching")


@dataclass
class MarketMatch:
    """A matched market with scoring details."""
    market_id: str
    question: str
    yes_price: float
    combined_score: float
    tfidf_score: float
    entity_score: float
    shared_entities: List[str]
    category: str = ""
    platform: str = "polymarket"


class MarketIndex:
    """
    Unified market matching index.

    Combines:
    1. TF-IDF similarity for keyword matching
    2. Entity overlap for named entity matching

    Final score = 0.6 * tfidf + 0.4 * entity_overlap
    """

    def __init__(
        self,
        tfidf_weight: float = 0.6,
        entity_weight: float = 0.4,
        min_score: float = 0.2,
    ):
        self.tfidf_weight = tfidf_weight
        self.entity_weight = entity_weight
        self.min_score = min_score

        self._tfidf = TFIDFMatcher(min_similarity=0.1)
        self._entities = EntityExtractor()

        # Market data cache
        self._markets: Dict[str, dict] = {}
        self._market_entities: Dict[str, set] = {}

    def build_index(self, markets: List[dict]):
        """
        Build the market index from market data.

        Args:
            markets: List of market dicts with at minimum:
                     - condition_id or id
                     - question
                     - yes_price (optional)
        """
        # Build TF-IDF index
        self._tfidf.build_index(markets)

        # Build entity index
        self._markets.clear()
        self._market_entities.clear()

        for market in markets:
            market_id = market.get("condition_id") or market.get("id", "")
            if not market_id:
                continue

            self._markets[market_id] = market
            question = market.get("question", "")
            description = market.get("description", "")
            text = f"{question} {description}"

            self._market_entities[market_id] = self._entities.extract_for_matching(text)

        logger.info(f"Market index built: {len(self._markets)} markets")

    def find_matches(
        self,
        cluster: EventCluster,
        top_k: int = 10,
    ) -> List[MarketMatch]:
        """
        Find markets matching an event cluster.

        Args:
            cluster: Event cluster to match
            top_k: Maximum results to return

        Returns:
            List of MarketMatch objects sorted by score
        """
        # Build query from cluster
        query = f"{cluster.headline} {cluster.summary}"
        query_entities = self._entities.extract_for_matching(query)

        # Add cluster entities if available
        if cluster.entities:
            query_entities.update(cluster.entities)

        # Get TF-IDF matches
        tfidf_matches = self._tfidf.find_matches(query, top_k=top_k * 2)

        # Score all candidates
        candidates: List[MarketMatch] = []

        for market_id, tfidf_score in tfidf_matches:
            market = self._markets.get(market_id)
            if not market:
                continue

            # Calculate entity overlap
            market_entities = self._market_entities.get(market_id, set())
            if query_entities and market_entities:
                shared = query_entities & market_entities
                entity_score = len(shared) / min(len(query_entities), len(market_entities))
            else:
                shared = set()
                entity_score = 0.0

            # Combined score
            combined = (
                self.tfidf_weight * tfidf_score +
                self.entity_weight * entity_score
            )

            if combined >= self.min_score:
                candidates.append(MarketMatch(
                    market_id=market_id,
                    question=market.get("question", ""),
                    yes_price=market.get("yes_price", 0.5),
                    combined_score=combined,
                    tfidf_score=tfidf_score,
                    entity_score=entity_score,
                    shared_entities=list(shared),
                    category=market.get("category", ""),
                    platform=market.get("platform", "polymarket"),
                ))

        # Sort by combined score
        candidates.sort(key=lambda m: m.combined_score, reverse=True)

        return candidates[:top_k]

    def find_by_entities(
        self,
        entities: List[str],
        top_k: int = 10,
    ) -> List[MarketMatch]:
        """
        Find markets by entity overlap only.
        Useful when you have specific entities to match.
        """
        query_entities = set(entities)
        candidates = []

        for market_id, market_entities in self._market_entities.items():
            if not market_entities:
                continue

            shared = query_entities & market_entities
            if not shared:
                continue

            score = len(shared) / min(len(query_entities), len(market_entities))
            market = self._markets.get(market_id, {})

            candidates.append(MarketMatch(
                market_id=market_id,
                question=market.get("question", ""),
                yes_price=market.get("yes_price", 0.5),
                combined_score=score,
                tfidf_score=0.0,
                entity_score=score,
                shared_entities=list(shared),
                category=market.get("category", ""),
                platform=market.get("platform", "polymarket"),
            ))

        candidates.sort(key=lambda m: m.combined_score, reverse=True)
        return candidates[:top_k]

    def find_by_query(
        self,
        query: str,
        top_k: int = 10,
    ) -> List[MarketMatch]:
        """
        Find markets by text query.
        Combines TF-IDF and entity matching.
        """
        # Extract entities from query
        query_entities = self._entities.extract_for_matching(query)

        # Get TF-IDF matches
        tfidf_matches = self._tfidf.find_matches(query, top_k=top_k * 2)

        candidates = []
        for market_id, tfidf_score in tfidf_matches:
            market = self._markets.get(market_id)
            if not market:
                continue

            market_entities = self._market_entities.get(market_id, set())
            if query_entities and market_entities:
                shared = query_entities & market_entities
                entity_score = len(shared) / min(len(query_entities), len(market_entities))
            else:
                shared = set()
                entity_score = 0.0

            combined = (
                self.tfidf_weight * tfidf_score +
                self.entity_weight * entity_score
            )

            candidates.append(MarketMatch(
                market_id=market_id,
                question=market.get("question", ""),
                yes_price=market.get("yes_price", 0.5),
                combined_score=combined,
                tfidf_score=tfidf_score,
                entity_score=entity_score,
                shared_entities=list(shared),
                category=market.get("category", ""),
                platform=market.get("platform", "polymarket"),
            ))

        candidates.sort(key=lambda m: m.combined_score, reverse=True)
        return candidates[:top_k]

    def get_market(self, market_id: str) -> Optional[dict]:
        """Get market data by ID."""
        return self._markets.get(market_id)

    def get_markets_as_dicts(self, market_ids: List[str]) -> List[dict]:
        """Get multiple markets as dicts for NLP pipeline."""
        return [
            self._markets[mid]
            for mid in market_ids
            if mid in self._markets
        ]

    @property
    def index_size(self) -> int:
        """Number of indexed markets."""
        return len(self._markets)

    def refresh(self, markets: List[dict]):
        """Refresh the index with new market data."""
        self.build_index(markets)
