"""
TFIDFMatcher — keyword similarity matching using TF-IDF vectors.

Uses scikit-learn's TfidfVectorizer for fast text similarity.
"""

import re
from typing import List, Tuple, Optional
import numpy as np

try:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
    SKLEARN_AVAILABLE = True
except ImportError:
    SKLEARN_AVAILABLE = False


class TFIDFMatcher:
    """
    TF-IDF based text similarity matcher.
    Used to find markets whose questions match event descriptions.
    """

    def __init__(self, min_similarity: float = 0.15):
        self.min_similarity = min_similarity
        self._vectorizer: Optional["TfidfVectorizer"] = None
        self._market_vectors = None
        self._market_ids: List[str] = []
        self._market_texts: List[str] = []

        if not SKLEARN_AVAILABLE:
            raise ImportError(
                "scikit-learn is required for TFIDFMatcher. "
                "Install with: pip install scikit-learn"
            )

    def build_index(self, markets: List[dict]):
        """
        Build TF-IDF index from market data.

        Args:
            markets: List of market dicts with 'condition_id' and 'question' keys
        """
        self._market_ids = []
        self._market_texts = []

        for market in markets:
            market_id = market.get("condition_id") or market.get("id", "")
            question = market.get("question", "")
            description = market.get("description", "")

            if market_id and question:
                self._market_ids.append(market_id)
                # Combine question and description for richer matching
                text = f"{question} {description}".strip()
                self._market_texts.append(self._preprocess(text))

        if not self._market_texts:
            return

        # Build vectorizer and transform
        self._vectorizer = TfidfVectorizer(
            lowercase=True,
            stop_words="english",
            ngram_range=(1, 2),  # Unigrams and bigrams
            max_features=10000,
            min_df=1,
            max_df=0.95,
        )

        self._market_vectors = self._vectorizer.fit_transform(self._market_texts)

    def find_matches(
        self,
        query: str,
        top_k: int = 10,
        min_similarity: Optional[float] = None,
    ) -> List[Tuple[str, float]]:
        """
        Find markets matching a query.

        Args:
            query: Search query (event headline/description)
            top_k: Maximum number of results
            min_similarity: Override default similarity threshold

        Returns:
            List of (market_id, similarity_score) tuples
        """
        if self._vectorizer is None or self._market_vectors is None:
            return []

        threshold = min_similarity or self.min_similarity

        # Preprocess and vectorize query
        query_processed = self._preprocess(query)
        query_vector = self._vectorizer.transform([query_processed])

        # Calculate similarities
        similarities = cosine_similarity(query_vector, self._market_vectors)[0]

        # Get top matches above threshold
        indices = np.argsort(similarities)[::-1][:top_k * 2]  # Get extra for filtering

        matches = []
        for idx in indices:
            score = float(similarities[idx])
            if score >= threshold:
                matches.append((self._market_ids[idx], score))
            if len(matches) >= top_k:
                break

        return matches

    def get_market_text(self, market_id: str) -> Optional[str]:
        """Get the indexed text for a market."""
        try:
            idx = self._market_ids.index(market_id)
            return self._market_texts[idx]
        except ValueError:
            return None

    def _preprocess(self, text: str) -> str:
        """Preprocess text for TF-IDF."""
        # Lowercase
        text = text.lower()

        # Remove URLs
        text = re.sub(r"https?://\S+", "", text)

        # Remove special characters but keep spaces
        text = re.sub(r"[^\w\s]", " ", text)

        # Collapse whitespace
        text = re.sub(r"\s+", " ", text).strip()

        return text

    def similarity(self, text1: str, text2: str) -> float:
        """Calculate similarity between two texts."""
        if self._vectorizer is None:
            # Build a temporary vectorizer
            temp_vectorizer = TfidfVectorizer(
                lowercase=True,
                stop_words="english",
            )
            vectors = temp_vectorizer.fit_transform([
                self._preprocess(text1),
                self._preprocess(text2),
            ])
            return float(cosine_similarity(vectors[0], vectors[1])[0, 0])

        # Use existing vectorizer
        texts = [self._preprocess(text1), self._preprocess(text2)]
        vectors = self._vectorizer.transform(texts)
        return float(cosine_similarity(vectors[0], vectors[1])[0, 0])

    @property
    def index_size(self) -> int:
        """Number of indexed markets."""
        return len(self._market_ids)
