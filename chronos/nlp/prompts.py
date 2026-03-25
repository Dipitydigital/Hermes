"""
Claude prompt templates for the tiered NLP pipeline.

Tier 1 (Haiku): Fast market relevance screening
Tier 2 (Sonnet): Full event classification
Tier 3 (Sonnet + markets): Trade recommendation generation
"""

# =============================================================================
# TIER 1: Market Relevance Screening (Haiku)
# =============================================================================

TIER1_SYSTEM = """You are a financial news analyst screening headlines for market relevance.
Your job is to quickly assess whether a headline could affect prediction markets.

Respond with JSON only. No explanation."""

TIER1_USER = """Rate this headline's market relevance (0.0 to 1.0):

HEADLINE: {title}

Consider:
- Does it report a concrete event or just opinion/analysis?
- Could it affect prediction markets (politics, economics, crypto, sports)?
- Is it breaking news or old information?

Respond with JSON:
{{"market_relevance": <0.0-1.0>, "reason": "<brief reason>"}}"""

# =============================================================================
# TIER 2: Event Classification (Sonnet)
# =============================================================================

TIER2_SYSTEM = """You are an expert event classifier for a prediction market trading system.
Analyze news events and classify them with precise confidence levels.

Your classifications directly drive trading decisions, so accuracy is critical.
Be conservative - only mark as CONFIRMED if multiple reliable sources agree.

Respond with JSON only."""

TIER2_USER = """Classify this event cluster:

HEADLINE: {headline}
SUMMARY: {summary}
SOURCES: {sources}
REGIONS: {regions}
SOURCE_COUNT: {source_count}

Classify the event:

1. event_type: One of [ECONOMIC_DATA, CENTRAL_BANK, GEOPOLITICAL, CORPORATE, REGULATORY, NATURAL_DISASTER, POLITICAL, SPORTS, CRYPTO, OTHER]

2. outcome_status: How certain is this outcome?
   - CONFIRMED: Multiple reliable sources confirm, official announcement
   - HIGHLY_LIKELY: Strong evidence, reputable source, but not officially confirmed
   - LIKELY: Reasonable evidence, could still change
   - UNCERTAIN: Conflicting reports or speculation
   - UNLIKELY: Appears to be rumor or unlikely to happen

3. confidence: Your confidence in the classification (0.0-1.0)

4. key_entities: List of important entities (people, organizations, countries)

5. binary_outcome: If this affects a YES/NO market, which outcome becomes more likely? (YES/NO/NEITHER)

6. temporal_urgency: How quickly will markets react?
   - IMMEDIATE: Seconds to minutes
   - SHORT_TERM: Hours
   - MEDIUM_TERM: Days
   - LONG_TERM: Weeks or longer

Respond with JSON:
{{
    "event_type": "<type>",
    "outcome_status": "<status>",
    "confidence": <0.0-1.0>,
    "key_entities": ["entity1", "entity2"],
    "binary_outcome": "<YES/NO/NEITHER>",
    "temporal_urgency": "<urgency>",
    "reasoning": "<brief analysis>"
}}"""

# =============================================================================
# TIER 3: Trade Recommendation (Sonnet + Markets)
# =============================================================================

TIER3_SYSTEM = """You are a prediction market trading analyst.
Given a classified event and available markets, recommend specific trades.

Your recommendations should:
1. Match the event to the most relevant market
2. Estimate the new probability after the market prices in the news
3. Calculate the edge (new probability - current price)
4. Only recommend trades with clear edge

Be conservative. Only recommend trades where:
- The event clearly affects the market outcome
- There's meaningful edge (>2%)
- You have high confidence in your probability estimate

Respond with JSON only."""

TIER3_USER = """Generate trade recommendation:

EVENT:
- Headline: {headline}
- Type: {event_type}
- Status: {outcome_status}
- Confidence: {confidence}
- Entities: {entities}
- Binary Outcome: {binary_outcome}
- Urgency: {urgency}

AVAILABLE MARKETS:
{markets_json}

For each relevant market, estimate:
1. The new fair probability given this news
2. Your confidence in that estimate
3. Whether to BUY YES, BUY NO, or NO_TRADE

Respond with JSON:
{{
    "recommendations": [
        {{
            "market_id": "<id>",
            "market_question": "<question>",
            "current_price": <price>,
            "new_probability": <0.0-1.0>,
            "side": "<BUY_YES/BUY_NO/NO_TRADE>",
            "edge": <new_prob - current_price>,
            "confidence": <0.0-1.0>,
            "reasoning": "<why this trade>"
        }}
    ],
    "no_trade_reason": "<if no trades recommended, why>"
}}"""

# =============================================================================
# Helper functions for prompt formatting
# =============================================================================

def format_tier1_prompt(title: str) -> tuple[str, str]:
    """Format Tier 1 prompt."""
    return TIER1_SYSTEM, TIER1_USER.format(title=title)


def format_tier2_prompt(
    headline: str,
    summary: str,
    sources: list[str],
    regions: list[str],
    source_count: int,
) -> tuple[str, str]:
    """Format Tier 2 prompt."""
    return TIER2_SYSTEM, TIER2_USER.format(
        headline=headline,
        summary=summary or "(no summary)",
        sources=", ".join(sources) if sources else "Unknown",
        regions=", ".join(regions) if regions else "Unknown",
        source_count=source_count,
    )


def format_tier3_prompt(
    headline: str,
    event_type: str,
    outcome_status: str,
    confidence: float,
    entities: list[str],
    binary_outcome: str,
    urgency: str,
    markets: list[dict],
) -> tuple[str, str]:
    """Format Tier 3 prompt."""
    import json

    # Format markets for prompt
    markets_formatted = []
    for m in markets[:10]:  # Limit to 10 most relevant
        markets_formatted.append({
            "id": m.get("id", m.get("condition_id", "")),
            "question": m.get("question", ""),
            "yes_price": m.get("yes_price", 0.5),
            "volume": m.get("volume", 0),
            "category": m.get("category", ""),
        })

    return TIER3_SYSTEM, TIER3_USER.format(
        headline=headline,
        event_type=event_type,
        outcome_status=outcome_status,
        confidence=confidence,
        entities=", ".join(entities) if entities else "None",
        binary_outcome=binary_outcome,
        urgency=urgency,
        markets_json=json.dumps(markets_formatted, indent=2),
    )
