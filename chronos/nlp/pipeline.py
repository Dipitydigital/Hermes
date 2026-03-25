"""
TieredNLPPipeline — Claude-powered event classification pipeline.

Tier 1 (Haiku): Fast screening of individual headlines
Tier 2 (Sonnet): Full classification of event clusters
Tier 3 (Sonnet): Trade recommendation with market context
"""

import asyncio
import json
import logging
from typing import Optional, List
from datetime import datetime, timezone

import anthropic

from chronos.feeds.headline import ChronosHeadline
from chronos.clustering.models import EventCluster
from chronos.nlp.prompts import (
    format_tier1_prompt,
    format_tier2_prompt,
    format_tier3_prompt,
)
from chronos.nlp.signals import (
    ChronosSignal,
    Tier1Result,
    Tier2Result,
    Tier3Result,
)
from chronos.config import (
    EventType,
    OutcomeStatus,
    TemporalUrgency,
    load_chronos_settings,
)

logger = logging.getLogger("chronos.nlp")


class TieredNLPPipeline:
    """
    Three-tier NLP pipeline using Claude models.

    Tier 1 (Haiku): Fast headline screening (~100ms, $0.00025/call)
    Tier 2 (Sonnet): Event classification (~500ms, $0.003/call)
    Tier 3 (Sonnet): Trade recommendation (~1s, $0.015/call)
    """

    # Model IDs
    TIER1_MODEL = "claude-3-5-haiku-20241022"
    TIER2_MODEL = "claude-sonnet-4-20250514"
    TIER3_MODEL = "claude-sonnet-4-20250514"

    def __init__(self, api_key: str, settings=None):
        self.settings = settings or load_chronos_settings()
        self.client = anthropic.AsyncAnthropic(api_key=api_key)

        # Thresholds
        self._tier1_threshold = self.settings.chronos_tier1_threshold
        self._tier2_min_confidence = self.settings.chronos_tier2_min_confidence

        # Rate limiting
        self._tier1_semaphore = asyncio.Semaphore(20)  # 20 concurrent
        self._tier2_semaphore = asyncio.Semaphore(5)   # 5 concurrent
        self._tier3_semaphore = asyncio.Semaphore(3)   # 3 concurrent

        # Stats
        self._stats = {
            "tier1_calls": 0,
            "tier1_passed": 0,
            "tier2_calls": 0,
            "tier2_escalated": 0,
            "tier3_calls": 0,
            "tier3_trades": 0,
        }

    async def process_headline_tier1(
        self, headline: ChronosHeadline
    ) -> Tier1Result:
        """
        Tier 1: Fast market relevance screening.
        Returns whether headline should proceed to clustering.
        """
        async with self._tier1_semaphore:
            try:
                system, user = format_tier1_prompt(headline.title)

                response = await self.client.messages.create(
                    model=self.TIER1_MODEL,
                    max_tokens=150,
                    system=system,
                    messages=[{"role": "user", "content": user}],
                )

                self._stats["tier1_calls"] += 1

                # Parse response
                content = response.content[0].text
                data = json.loads(content)

                relevance = float(data.get("market_relevance", 0))
                passed = relevance >= self._tier1_threshold

                if passed:
                    self._stats["tier1_passed"] += 1
                    headline.tier1_score = relevance
                    headline.tier1_processed = True

                return Tier1Result(
                    headline_id=headline.url_hash,
                    market_relevance=relevance,
                    passed=passed,
                    reasoning=data.get("reason", ""),
                )

            except json.JSONDecodeError:
                logger.warning(f"Tier 1 JSON parse error for: {headline.title[:50]}")
                return Tier1Result(headline_id=headline.url_hash, market_relevance=0)
            except Exception as e:
                logger.error(f"Tier 1 error: {e}")
                return Tier1Result(headline_id=headline.url_hash, market_relevance=0)

    async def process_cluster_tier2(
        self, cluster: EventCluster
    ) -> Tier2Result:
        """
        Tier 2: Full event classification.
        Classifies event type, outcome status, confidence, etc.
        """
        async with self._tier2_semaphore:
            try:
                system, user = format_tier2_prompt(
                    headline=cluster.headline,
                    summary=cluster.summary,
                    sources=cluster.sources,
                    regions=cluster.regions,
                    source_count=cluster.source_count,
                )

                response = await self.client.messages.create(
                    model=self.TIER2_MODEL,
                    max_tokens=500,
                    system=system,
                    messages=[{"role": "user", "content": user}],
                )

                self._stats["tier2_calls"] += 1

                # Parse response
                content = response.content[0].text
                data = json.loads(content)

                # Parse enums safely
                event_type = EventType.OTHER
                try:
                    event_type = EventType(data.get("event_type", "OTHER"))
                except ValueError:
                    pass

                outcome_status = OutcomeStatus.UNCERTAIN
                try:
                    outcome_status = OutcomeStatus(data.get("outcome_status", "UNCERTAIN"))
                except ValueError:
                    pass

                urgency = TemporalUrgency.MEDIUM_TERM
                try:
                    urgency = TemporalUrgency(data.get("temporal_urgency", "MEDIUM_TERM"))
                except ValueError:
                    pass

                confidence = float(data.get("confidence", 0.5))

                # Determine if should escalate to Tier 3
                escalate = (
                    outcome_status in [OutcomeStatus.CONFIRMED, OutcomeStatus.HIGHLY_LIKELY]
                    and confidence >= self._tier2_min_confidence
                )

                if escalate:
                    self._stats["tier2_escalated"] += 1

                # Update cluster
                cluster.event_type = event_type.value
                cluster.outcome_status = outcome_status.value
                cluster.confidence = confidence
                cluster.entities = data.get("key_entities", [])
                cluster.binary_outcome = data.get("binary_outcome", "")
                cluster.temporal_urgency = urgency.value
                cluster.tier2_processed = True

                return Tier2Result(
                    cluster_id=cluster.id,
                    event_type=event_type,
                    outcome_status=outcome_status,
                    confidence=confidence,
                    key_entities=data.get("key_entities", []),
                    binary_outcome=data.get("binary_outcome", ""),
                    temporal_urgency=urgency,
                    reasoning=data.get("reasoning", ""),
                    escalate_to_tier3=escalate,
                )

            except json.JSONDecodeError:
                logger.warning(f"Tier 2 JSON parse error for cluster: {cluster.id}")
                return Tier2Result(cluster_id=cluster.id)
            except Exception as e:
                logger.error(f"Tier 2 error: {e}")
                return Tier2Result(cluster_id=cluster.id)

    async def process_cluster_tier3(
        self,
        cluster: EventCluster,
        tier2_result: Tier2Result,
        markets: List[dict],
    ) -> List[Tier3Result]:
        """
        Tier 3: Trade recommendation generation.
        Matches event to markets and generates trade signals.
        """
        async with self._tier3_semaphore:
            try:
                system, user = format_tier3_prompt(
                    headline=cluster.headline,
                    event_type=tier2_result.event_type.value,
                    outcome_status=tier2_result.outcome_status.value,
                    confidence=tier2_result.confidence,
                    entities=tier2_result.key_entities,
                    binary_outcome=tier2_result.binary_outcome,
                    urgency=tier2_result.temporal_urgency.value,
                    markets=markets,
                )

                response = await self.client.messages.create(
                    model=self.TIER3_MODEL,
                    max_tokens=1000,
                    system=system,
                    messages=[{"role": "user", "content": user}],
                )

                self._stats["tier3_calls"] += 1

                # Parse response
                content = response.content[0].text
                data = json.loads(content)

                results = []
                recommendations = data.get("recommendations", [])

                for rec in recommendations:
                    side = rec.get("side", "NO_TRADE")
                    if side == "NO_TRADE":
                        continue

                    self._stats["tier3_trades"] += 1

                    result = Tier3Result(
                        cluster_id=cluster.id,
                        market_id=rec.get("market_id", ""),
                        market_question=rec.get("market_question", ""),
                        side="BUY" if side in ["BUY_YES", "BUY_NO"] else side,
                        model_probability=float(rec.get("new_probability", 0.5)),
                        delta=float(rec.get("edge", 0)),
                        confidence=float(rec.get("confidence", 0.5)),
                        reasoning=rec.get("reasoning", ""),
                    )
                    results.append(result)

                cluster.tier3_processed = True
                if results:
                    cluster.signal_generated = True

                return results

            except json.JSONDecodeError:
                logger.warning(f"Tier 3 JSON parse error for cluster: {cluster.id}")
                return []
            except Exception as e:
                logger.error(f"Tier 3 error: {e}")
                return []

    async def process_full_pipeline(
        self,
        cluster: EventCluster,
        markets: List[dict],
    ) -> Optional[ChronosSignal]:
        """
        Run full Tier 2 + Tier 3 pipeline on a cluster.
        Returns a ChronosSignal if a trade is recommended.
        """
        # Tier 2
        tier2_result = await self.process_cluster_tier2(cluster)

        if not tier2_result.escalate_to_tier3:
            logger.debug(f"Cluster {cluster.id[:8]} not escalated: {tier2_result.outcome_status}")
            return None

        # Tier 3
        tier3_results = await self.process_cluster_tier3(
            cluster, tier2_result, markets
        )

        if not tier3_results:
            logger.debug(f"Cluster {cluster.id[:8]} no trades recommended")
            return None

        # Take best recommendation
        best = max(tier3_results, key=lambda r: abs(r.delta) * r.confidence)

        # Build ChronosSignal
        signal = ChronosSignal(
            cluster_id=cluster.id,
            source_count=cluster.source_count,
            regions=cluster.regions,
            convergence_score=cluster.convergence_score,
            event_type=tier2_result.event_type,
            outcome_status=tier2_result.outcome_status,
            nlp_confidence=tier2_result.confidence,
            key_entities=tier2_result.key_entities,
            binary_outcome=tier2_result.binary_outcome,
            temporal_urgency=tier2_result.temporal_urgency,
            market_id=best.market_id,
            market_question=best.market_question,
            side=best.side,
            model_probability=best.model_probability,
            edge=best.delta,
            confidence=best.confidence,
            reasoning=best.reasoning,
            cluster_first_seen=cluster.first_seen,
        )

        logger.info(
            f"Signal generated: {signal.market_id[:20]} "
            f"edge={signal.edge:.2%} conf={signal.confidence:.2f}"
        )

        return signal

    async def batch_tier1(
        self, headlines: List[ChronosHeadline]
    ) -> List[ChronosHeadline]:
        """
        Run Tier 1 on a batch of headlines.
        Returns headlines that passed the threshold.
        """
        tasks = [self.process_headline_tier1(h) for h in headlines]
        results = await asyncio.gather(*tasks)

        passed = []
        for headline, result in zip(headlines, results):
            if result.passed:
                passed.append(headline)

        logger.info(f"Tier 1 batch: {len(passed)}/{len(headlines)} passed")
        return passed

    def get_stats(self) -> dict:
        """Get pipeline statistics."""
        return dict(self._stats)

    async def test_classification(self, headline: str) -> dict:
        """Test the classification pipeline with a sample headline."""
        test_headline = ChronosHeadline(
            title=headline,
            source="Test",
            region="US",
        )

        # Tier 1
        tier1 = await self.process_headline_tier1(test_headline)

        result = {
            "headline": headline,
            "tier1": {
                "market_relevance": tier1.market_relevance,
                "passed": tier1.passed,
                "reasoning": tier1.reasoning,
            },
        }

        if tier1.passed:
            # Create test cluster
            cluster = EventCluster(
                headline=headline,
                summary="",
                source_count=1,
                sources=["Test"],
                regions=["US"],
            )

            tier2 = await self.process_cluster_tier2(cluster)
            result["tier2"] = {
                "event_type": tier2.event_type.value,
                "outcome_status": tier2.outcome_status.value,
                "confidence": tier2.confidence,
                "entities": tier2.key_entities,
                "escalate": tier2.escalate_to_tier3,
                "reasoning": tier2.reasoning,
            }

        return result
