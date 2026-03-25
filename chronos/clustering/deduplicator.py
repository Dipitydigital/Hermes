"""
HeadlineDeduplicator — Jaccard similarity-based deduplication.

Identifies duplicate/similar headlines across sources to prevent
over-counting the same story from multiple outlets.
"""

import re
from typing import Optional, Set, Tuple
from collections import defaultdict

from chronos.feeds.headline import ChronosHeadline


class HeadlineDeduplicator:
    """
    Deduplicates headlines using URL hash and Jaccard similarity.

    Two-stage deduplication:
    1. Exact URL match (fast, hash-based)
    2. Content similarity (Jaccard on normalized tokens)
    """

    def __init__(self, jaccard_threshold: float = 0.3):
        self.jaccard_threshold = jaccard_threshold
        self._url_hashes: Set[str] = set()
        self._content_hashes: dict[str, str] = {}  # content_hash -> cluster_id
        self._token_sets: dict[str, Set[str]] = {}  # headline_id -> token set

    def is_duplicate(self, headline: ChronosHeadline) -> Tuple[bool, Optional[str]]:
        """
        Check if headline is a duplicate.

        Returns:
            (is_duplicate, existing_cluster_id or None)
        """
        # Stage 1: Exact URL match
        if headline.url_hash in self._url_hashes:
            cluster_id = self._content_hashes.get(headline.content_hash)
            return True, cluster_id

        # Stage 2: Content similarity
        tokens = self._tokenize(headline.title)
        if len(tokens) < 3:
            # Too short to compare meaningfully
            return False, None

        for existing_id, existing_tokens in self._token_sets.items():
            similarity = self._jaccard_similarity(tokens, existing_tokens)
            if similarity >= self.jaccard_threshold:
                cluster_id = self._content_hashes.get(existing_id)
                return True, cluster_id

        return False, None

    def add_headline(self, headline: ChronosHeadline, cluster_id: str):
        """Add a headline to the deduplication index."""
        self._url_hashes.add(headline.url_hash)
        self._content_hashes[headline.content_hash] = cluster_id

        tokens = self._tokenize(headline.title)
        if len(tokens) >= 3:
            self._token_sets[headline.content_hash] = tokens

    def find_similar(
        self, headline: ChronosHeadline, min_similarity: float = 0.2
    ) -> list[Tuple[str, float]]:
        """
        Find all similar headlines above threshold.

        Returns:
            List of (headline_id, similarity_score) sorted by score descending
        """
        tokens = self._tokenize(headline.title)
        if len(tokens) < 3:
            return []

        similar = []
        for existing_id, existing_tokens in self._token_sets.items():
            similarity = self._jaccard_similarity(tokens, existing_tokens)
            if similarity >= min_similarity:
                similar.append((existing_id, similarity))

        similar.sort(key=lambda x: x[1], reverse=True)
        return similar

    def _tokenize(self, text: str) -> Set[str]:
        """
        Tokenize and normalize text for comparison.

        - Lowercase
        - Remove punctuation
        - Remove common stopwords
        - Keep only tokens >= 3 chars
        """
        # Lowercase and remove punctuation
        text = text.lower()
        text = re.sub(r"[^\w\s]", " ", text)

        # Split into tokens
        tokens = text.split()

        # Remove stopwords
        stopwords = {
            "the", "a", "an", "is", "are", "was", "were", "be", "been",
            "being", "have", "has", "had", "do", "does", "did", "will",
            "would", "could", "should", "may", "might", "must", "shall",
            "can", "to", "of", "in", "for", "on", "with", "at", "by",
            "from", "as", "into", "through", "during", "before", "after",
            "above", "below", "between", "under", "again", "further",
            "then", "once", "here", "there", "when", "where", "why",
            "how", "all", "each", "few", "more", "most", "other", "some",
            "such", "no", "nor", "not", "only", "own", "same", "so",
            "than", "too", "very", "just", "and", "but", "if", "or",
            "because", "until", "while", "this", "that", "these", "those",
            "says", "said", "report", "reports", "new", "news",
        }

        # Filter tokens
        filtered = {t for t in tokens if len(t) >= 3 and t not in stopwords}
        return filtered

    def _jaccard_similarity(self, set1: Set[str], set2: Set[str]) -> float:
        """Calculate Jaccard similarity between two sets."""
        if not set1 or not set2:
            return 0.0
        intersection = len(set1 & set2)
        union = len(set1 | set2)
        return intersection / union if union > 0 else 0.0

    def get_cluster_id(self, headline: ChronosHeadline) -> Optional[str]:
        """Get the cluster ID for a headline if it exists."""
        return self._content_hashes.get(headline.content_hash)

    def cleanup(self, max_entries: int = 10000):
        """Clean up old entries to prevent memory growth."""
        if len(self._url_hashes) > max_entries:
            # Keep most recent half
            self._url_hashes = set(list(self._url_hashes)[-max_entries // 2:])

        if len(self._token_sets) > max_entries:
            # Keep most recent half
            keys = list(self._token_sets.keys())[-max_entries // 2:]
            self._token_sets = {k: self._token_sets[k] for k in keys}
            self._content_hashes = {
                k: v for k, v in self._content_hashes.items() if k in keys
            }

    def get_stats(self) -> dict:
        """Get deduplication statistics."""
        return {
            "url_hashes": len(self._url_hashes),
            "content_entries": len(self._content_hashes),
            "token_sets": len(self._token_sets),
        }
