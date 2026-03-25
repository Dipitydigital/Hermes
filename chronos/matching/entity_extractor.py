"""
EntityExtractor — simple named entity recognition for market matching.

Uses pattern matching and gazetteers rather than full NER models
for speed and simplicity.
"""

import re
from typing import List, Set, Tuple
from dataclasses import dataclass


@dataclass
class Entity:
    """An extracted entity."""
    text: str
    type: str  # PERSON, ORG, LOCATION, EVENT, etc.
    normalized: str  # Normalized form for matching


# Common entity patterns
PATTERNS = {
    # Money amounts
    "MONEY": r"\$[\d,]+(?:\.\d{2})?(?:\s*(?:billion|million|trillion|B|M|T))?",
    # Percentages
    "PERCENT": r"\d+(?:\.\d+)?%|(?:\d+(?:\.\d+)?\s*(?:percent|percentage|bps|basis points))",
    # Dates
    "DATE": r"(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2}(?:,?\s+\d{4})?",
}

# Gazetteers for entity recognition
PEOPLE = {
    # US Politics
    "trump": "Donald Trump",
    "biden": "Joe Biden",
    "harris": "Kamala Harris",
    "desantis": "Ron DeSantis",
    "newsom": "Gavin Newsom",
    "mcconnell": "Mitch McConnell",
    "pelosi": "Nancy Pelosi",
    "schumer": "Chuck Schumer",
    # World Leaders
    "putin": "Vladimir Putin",
    "xi": "Xi Jinping",
    "zelensky": "Volodymyr Zelensky",
    "netanyahu": "Benjamin Netanyahu",
    "modi": "Narendra Modi",
    "sunak": "Rishi Sunak",
    "macron": "Emmanuel Macron",
    "scholz": "Olaf Scholz",
    # Central Bankers
    "powell": "Jerome Powell",
    "lagarde": "Christine Lagarde",
    "yellen": "Janet Yellen",
    # Tech
    "musk": "Elon Musk",
    "zuckerberg": "Mark Zuckerberg",
    "bezos": "Jeff Bezos",
    "altman": "Sam Altman",
}

ORGANIZATIONS = {
    # Central Banks
    "fed": "Federal Reserve",
    "federal reserve": "Federal Reserve",
    "fomc": "Federal Reserve",
    "ecb": "European Central Bank",
    "boj": "Bank of Japan",
    "boe": "Bank of England",
    "rba": "Reserve Bank of Australia",
    "pboc": "People's Bank of China",
    # Government
    "white house": "White House",
    "congress": "US Congress",
    "senate": "US Senate",
    "sec": "SEC",
    "doj": "Department of Justice",
    "fbi": "FBI",
    "cia": "CIA",
    "pentagon": "Pentagon",
    "nato": "NATO",
    "eu": "European Union",
    "un": "United Nations",
    "imf": "IMF",
    "opec": "OPEC",
    # Companies
    "apple": "Apple",
    "google": "Google",
    "microsoft": "Microsoft",
    "amazon": "Amazon",
    "meta": "Meta",
    "nvidia": "NVIDIA",
    "tesla": "Tesla",
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    # Crypto
    "bitcoin": "Bitcoin",
    "ethereum": "Ethereum",
    "binance": "Binance",
    "coinbase": "Coinbase",
}

LOCATIONS = {
    # Countries
    "us": "United States",
    "usa": "United States",
    "united states": "United States",
    "america": "United States",
    "china": "China",
    "russia": "Russia",
    "ukraine": "Ukraine",
    "israel": "Israel",
    "iran": "Iran",
    "taiwan": "Taiwan",
    "japan": "Japan",
    "uk": "United Kingdom",
    "germany": "Germany",
    "france": "France",
    # Regions
    "middle east": "Middle East",
    "gaza": "Gaza",
    "west bank": "West Bank",
    "crimea": "Crimea",
}

EVENTS = {
    # Elections
    "election": "Election",
    "presidential election": "Presidential Election",
    "midterm": "Midterm Election",
    "primary": "Primary Election",
    # Economic
    "rate hike": "Interest Rate Hike",
    "rate cut": "Interest Rate Cut",
    "inflation": "Inflation",
    "recession": "Recession",
    "jobs report": "Employment Report",
    "gdp": "GDP Report",
    "cpi": "CPI Report",
    # Crypto
    "halving": "Bitcoin Halving",
    "etf": "ETF",
    "bitcoin etf": "Bitcoin ETF",
}


class EntityExtractor:
    """
    Extracts named entities from text using patterns and gazetteers.
    Optimized for speed over accuracy - uses simple matching.
    """

    def __init__(self):
        # Compile patterns
        self._patterns = {k: re.compile(v, re.IGNORECASE) for k, v in PATTERNS.items()}

        # Build lookup tables (lowercase -> normalized)
        self._people = {k.lower(): v for k, v in PEOPLE.items()}
        self._orgs = {k.lower(): v for k, v in ORGANIZATIONS.items()}
        self._locations = {k.lower(): v for k, v in LOCATIONS.items()}
        self._events = {k.lower(): v for k, v in EVENTS.items()}

    def extract(self, text: str) -> List[Entity]:
        """Extract all entities from text."""
        entities = []
        text_lower = text.lower()

        # Pattern-based extraction
        for entity_type, pattern in self._patterns.items():
            for match in pattern.finditer(text):
                entities.append(Entity(
                    text=match.group(),
                    type=entity_type,
                    normalized=match.group(),
                ))

        # Gazetteer-based extraction
        entities.extend(self._extract_from_gazetteer(text_lower, self._people, "PERSON"))
        entities.extend(self._extract_from_gazetteer(text_lower, self._orgs, "ORG"))
        entities.extend(self._extract_from_gazetteer(text_lower, self._locations, "LOCATION"))
        entities.extend(self._extract_from_gazetteer(text_lower, self._events, "EVENT"))

        # Deduplicate by normalized form
        seen = set()
        unique = []
        for e in entities:
            key = (e.normalized, e.type)
            if key not in seen:
                seen.add(key)
                unique.append(e)

        return unique

    def _extract_from_gazetteer(
        self,
        text_lower: str,
        gazetteer: dict,
        entity_type: str,
    ) -> List[Entity]:
        """Extract entities matching gazetteer entries."""
        entities = []

        for key, normalized in gazetteer.items():
            # Word boundary matching
            pattern = r"\b" + re.escape(key) + r"\b"
            if re.search(pattern, text_lower):
                entities.append(Entity(
                    text=key,
                    type=entity_type,
                    normalized=normalized,
                ))

        return entities

    def extract_for_matching(self, text: str) -> Set[str]:
        """
        Extract entities and return normalized forms for market matching.
        Returns a set of normalized entity strings.
        """
        entities = self.extract(text)
        return {e.normalized for e in entities}

    def get_entity_overlap(
        self,
        text1: str,
        text2: str,
    ) -> Tuple[float, Set[str]]:
        """
        Calculate entity overlap between two texts.
        Returns (overlap_score, shared_entities).
        """
        entities1 = self.extract_for_matching(text1)
        entities2 = self.extract_for_matching(text2)

        if not entities1 or not entities2:
            return 0.0, set()

        shared = entities1 & entities2
        overlap = len(shared) / min(len(entities1), len(entities2))

        return overlap, shared
