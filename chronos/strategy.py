"""
ChronosStrategy — timezone arbitrage strategy for Hermes.

Integrates all Chronos components into a single BaseStrategy-compatible class:
- Feed management (RSS + Twitter)
- Event clustering
- Tiered NLP pipeline
- Market matching
- Phase-aware risk management
"""

import asyncio
import logging
from typing import Optional, List
from datetime import datetime, timezone

from strategies.base import BaseStrategy
from core.market import TradeSignal, Market, Side

from chronos.config import load_chronos_settings, OutcomeStatus
from chronos.feeds.manager import ChronosFeedManager
from chronos.feeds.headline import ChronosHeadline
from chronos.clustering.engine import EventClusterEngine
from chronos.clustering.models import EventCluster
from chronos.nlp.pipeline import TieredNLPPipeline
from chronos.nlp.signals import ChronosSignal
from chronos.matching.market_index import MarketIndex
from chronos.portfolio.phase_manager import PhaseManager

logger = logging.getLogger("chronos.strategy")


class ChronosStrategy(BaseStrategy):
    """
    Chronos timezone arbitrage strategy.

    Monitors global news sources with timezone advantages, clusters
    related headlines, classifies events with Claude, matches to
    prediction markets, and generates trade signals.

    Lifecycle:
    1. Feed polling → new headlines
    2. Tier 1 screening → filter irrelevant
    3. Clustering → group related headlines
    4. Tier 2 classification → event type, confidence
    5. Tier 3 recommendation → market match, trade signal
    6. Phase validation → risk check, position sizing
    """

    name = "chronos"
    description = "Timezone arbitrage via multi-source news correlation"

    def __init__(self, client, settings, anthropic_api_key: str = ""):
        super().__init__(client, settings)

        # Load Chronos-specific settings
        self.chronos_settings = load_chronos_settings()

        # Get API key from settings if not provided
        if not anthropic_api_key:
            anthropic_api_key = getattr(settings, "anthropic_api_key", "")

        # Initialize components
        self._feed_manager = ChronosFeedManager(
            settings=self.chronos_settings,
            on_headline=self._on_headline,
        )

        self._cluster_engine = EventClusterEngine(
            settings=self.chronos_settings,
            on_cluster_ready=self._on_cluster_ready,
        )

        self._nlp_pipeline = TieredNLPPipeline(
            api_key=anthropic_api_key,
            settings=self.chronos_settings,
        )

        self._market_index = MarketIndex()

        self._phase_manager = PhaseManager(
            settings=self.chronos_settings,
            initial_bankroll=settings.bankroll,
        )

        # Pending signals queue
        self._pending_signals: asyncio.Queue[ChronosSignal] = asyncio.Queue()

        # State
        self._initialized = False
        self._last_market_refresh = 0
        self._market_refresh_interval = 300  # 5 minutes

        # Secondary exchange clients
        self._kalshi_client = None
        self._poly_client = None

    async def initialize(self):
        """Initialize all components."""
        if self._initialized:
            return

        # Start feed manager
        await self._feed_manager.start()

        # Build initial market index
        await self._refresh_markets()

        self._initialized = True
        logger.info("ChronosStrategy initialized")

    async def shutdown(self):
        """Shutdown all components."""
        await self._feed_manager.stop()
        self._initialized = False
        logger.info("ChronosStrategy shutdown")

    def set_kalshi_client(self, client):
        """Set Kalshi client for multi-exchange support."""
        self._kalshi_client = client

    def set_poly_client(self, client):
        """Set Polymarket client for multi-exchange support."""
        self._poly_client = client

    async def scan(self) -> List[TradeSignal]:
        """
        Main scan loop — called each tick by Hermes.

        1. Poll feeds for new headlines
        2. Run Tier 1 screening
        3. Process pending escalated clusters
        4. Return generated signals
        """
        if not self._initialized:
            await self.initialize()

        signals = []

        # Refresh markets periodically
        now = datetime.now(timezone.utc).timestamp()
        if now - self._last_market_refresh > self._market_refresh_interval:
            await self._refresh_markets()

        # Poll feeds
        headlines = await self._feed_manager.poll()

        if headlines:
            # Tier 1 screening
            passed = await self._nlp_pipeline.batch_tier1(headlines)

            # Process passed headlines through clustering
            for headline in passed:
                await self._cluster_engine.process_headline(headline)

        # Process any escalated clusters
        escalated = self._cluster_engine.get_escalated_clusters()
        for cluster in escalated:
            signal = await self._process_cluster(cluster)
            if signal:
                # Validate through phase manager
                velocity = self._cluster_engine.get_velocity()
                approved, reason, size = await self._phase_manager.validate_trade(
                    signal, velocity
                )

                if approved:
                    trade_signal = self._convert_to_trade_signal(signal, size)
                    signals.append(trade_signal)
                    self._signals_generated += 1
                    logger.info(f"Signal generated: {trade_signal.market_id[:30]} edge={trade_signal.edge:.2%}")
                else:
                    logger.debug(f"Signal rejected: {reason}")

        # Cleanup stale clusters
        self._cluster_engine.cleanup_stale()

        return signals

    async def evaluate(self, market: Market) -> Optional[TradeSignal]:
        """
        Evaluate a specific market for Chronos opportunities.
        Not typically used — Chronos is event-driven, not market-driven.
        """
        # Could implement market-specific scanning here if needed
        return None

    async def _on_headline(self, headline: ChronosHeadline):
        """Callback when new headline received from feeds."""
        # Headlines are processed in scan() after batch Tier 1
        pass

    async def _on_cluster_ready(self, cluster: EventCluster):
        """Callback when cluster is ready for escalation."""
        # Clusters are processed in scan() loop
        logger.debug(f"Cluster ready: {cluster.headline[:50]}...")

    async def _process_cluster(self, cluster: EventCluster) -> Optional[ChronosSignal]:
        """Process an escalated cluster through Tier 2 and Tier 3."""
        # Get relevant markets for Tier 3
        matches = self._market_index.find_matches(cluster, top_k=10)

        if not matches:
            logger.debug(f"No market matches for cluster: {cluster.id[:8]}")
            self._cluster_engine.mark_processed(cluster.id, 2)
            return None

        # Convert matches to market dicts
        market_dicts = []
        for match in matches:
            market = self._market_index.get_market(match.market_id)
            if market:
                market_dicts.append(market)

        # Run full pipeline
        signal = await self._nlp_pipeline.process_full_pipeline(cluster, market_dicts)

        if signal:
            # Enrich with market data
            market = self._market_index.get_market(signal.market_id)
            if market:
                signal.market_price = market.get("yes_price", 0.5)
                signal.token_id = market.get("yes_token_id", "")
                signal.platform = market.get("platform", "polymarket")

                # Calculate edge
                if signal.binary_outcome == "NO":
                    # Betting on NO outcome
                    signal.side = "SELL"
                    signal.edge = signal.market_price - (1 - signal.model_probability)
                else:
                    # Betting on YES outcome
                    signal.side = "BUY"
                    signal.edge = signal.model_probability - signal.market_price

        return signal

    async def _refresh_markets(self):
        """Refresh market index from exchanges."""
        markets = []

        try:
            # Get Polymarket markets
            if self.client:
                poly_markets = await self.client.get_active_markets(limit=200)
                for m in poly_markets:
                    markets.append({
                        "condition_id": m.condition_id,
                        "id": m.condition_id,
                        "question": m.question,
                        "description": m.description,
                        "yes_price": m.yes_price,
                        "yes_token_id": m.yes_token_id,
                        "no_token_id": m.no_token_id,
                        "category": m.category,
                        "volume": m.volume,
                        "platform": "polymarket",
                    })

            # Get Kalshi markets
            if self._kalshi_client:
                kalshi_markets = await self._kalshi_client.get_active_markets(limit=200)
                for m in kalshi_markets:
                    markets.append({
                        "condition_id": m.condition_id,
                        "id": m.condition_id,
                        "question": m.question,
                        "description": m.description,
                        "yes_price": m.yes_price,
                        "yes_token_id": m.yes_token_id,
                        "category": m.category,
                        "volume": m.volume,
                        "platform": "kalshi",
                    })

            if markets:
                self._market_index.build_index(markets)
                self._last_market_refresh = datetime.now(timezone.utc).timestamp()
                logger.info(f"Market index refreshed: {len(markets)} markets")

        except Exception as e:
            logger.error(f"Market refresh failed: {e}")

    def _convert_to_trade_signal(
        self,
        chronos_signal: ChronosSignal,
        position_size: float,
    ) -> TradeSignal:
        """Convert ChronosSignal to core TradeSignal."""
        return TradeSignal(
            strategy=self.name,
            market_id=chronos_signal.market_id,
            token_id=chronos_signal.token_id,
            side=Side.BUY if chronos_signal.side == "BUY" else Side.SELL,
            confidence=chronos_signal.confidence,
            model_probability=chronos_signal.model_probability,
            market_price=chronos_signal.market_price,
            edge=chronos_signal.edge,
            suggested_size=position_size,
            reasoning=chronos_signal.reasoning,
            platform=chronos_signal.platform,
        )

    def update_bankroll(self, new_bankroll: float, pnl: float = 0.0):
        """Update bankroll in phase manager."""
        self._phase_manager.update_bankroll(new_bankroll, pnl)

    def get_status(self) -> dict:
        """Get strategy status for dashboard."""
        return {
            "name": self.name,
            "active": self._active,
            "initialized": self._initialized,
            "signals_generated": self._signals_generated,
            "phase": self._phase_manager.get_status(),
            "feeds": self._feed_manager.get_stats(),
            "clusters": self._cluster_engine.get_stats(),
            "nlp": self._nlp_pipeline.get_stats(),
            "markets_indexed": self._market_index.index_size,
        }

    @property
    def phase(self):
        """Current portfolio phase."""
        return self._phase_manager.phase

    @property
    def phase_progress(self) -> dict:
        """Phase progress info."""
        return self._phase_manager.get_progress()
