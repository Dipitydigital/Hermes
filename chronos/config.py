"""
Chronos configuration — extends base Hermes settings with timezone arbitrage parameters.

AGGRESSIVE model targeting $500k/year withdrawable profit through high-volume
compounding trades with milestone-based protection floors.
"""

from pydantic import Field
from pydantic_settings import BaseSettings
from typing import Optional

# Import all enums from phase_config (source of truth for all Chronos types)
from chronos.portfolio.phase_config import (
    Phase,
    OutcomeStatus,
    EventType,
    TemporalUrgency,
)


class ChronosSettings(BaseSettings):
    """Chronos-specific configuration, loaded from .env."""

    # -- Feature Flags --------------------------------------------------------
    chronos_enabled: bool = Field(default=True, description="Enable Chronos strategy")

    # -- NLP Pipeline Thresholds ----------------------------------------------
    chronos_tier1_threshold: float = Field(
        default=0.5,
        description="Minimum market relevance score to pass Tier 1 (Haiku)"
    )
    chronos_tier2_min_confidence: float = Field(
        default=0.6,
        description="Minimum confidence for Tier 2 classification"
    )

    # -- Clustering Parameters ------------------------------------------------
    chronos_min_sources: int = Field(
        default=3,
        description="Minimum sources to form a valid cluster"
    )
    chronos_min_regions: int = Field(
        default=2,
        description="Minimum regions for high-confidence cluster"
    )
    chronos_cluster_window_seconds: int = Field(
        default=300,
        description="Time window for clustering related headlines (5 min)"
    )
    chronos_jaccard_threshold: float = Field(
        default=0.3,
        description="Jaccard similarity threshold for headline deduplication"
    )

    # -- Phase Thresholds (bankroll boundaries) -------------------------------
    # AGGRESSIVE model: SEED → GROWTH → SCALE → HARVEST
    chronos_phase_seed_max: float = Field(
        default=1000.0,
        description="Max bankroll for SEED phase (maximum aggression)"
    )
    chronos_phase_growth_max: float = Field(
        default=10000.0,
        description="Max bankroll for GROWTH phase"
    )
    chronos_phase_scale_max: float = Field(
        default=100000.0,
        description="Max bankroll for SCALE phase (HARVEST after)"
    )

    # NOTE: Phase risk parameters are now defined in phase_config.py
    # which uses the AGGRESSIVE model with:
    # - SEED: 80% max position, 75% Kelly, 30% daily loss limit
    # - GROWTH: 60% max position, 65% Kelly, 20% daily loss limit
    # - SCALE: 40% max position, 55% Kelly, 15% daily loss limit
    # - HARVEST: 30% max position, 50% Kelly, 10% daily loss limit

    # -- Circuit Breakers -----------------------------------------------------
    chronos_consecutive_loss_limit: int = Field(
        default=3,
        description="Consecutive losses before 2hr pause"
    )
    chronos_drawdown_limit: float = Field(
        default=0.30,
        description="30% drawdown from peak triggers full stop"
    )
    chronos_velocity_spike_threshold: int = Field(
        default=50,
        description="Articles per minute threshold for velocity spike"
    )
    chronos_velocity_pause_seconds: int = Field(
        default=300,
        description="Pause duration after velocity spike (5 min)"
    )
    chronos_win_rate_window: int = Field(
        default=20,
        description="Rolling window for win rate calculation"
    )
    chronos_win_rate_min: float = Field(
        default=0.40,
        description="Minimum win rate before size reduction"
    )

    # -- Feed Configuration ---------------------------------------------------
    chronos_feed_refresh_japan: int = Field(default=15, description="Japan feed refresh (seconds)")
    chronos_feed_refresh_australia: int = Field(default=20, description="Australia feed refresh")
    chronos_feed_refresh_middle_east: int = Field(default=20, description="Middle East feed refresh")
    chronos_feed_refresh_europe: int = Field(default=15, description="Europe feed refresh")

    # -- Twitter/X Configuration ----------------------------------------------
    twitter_enabled: bool = Field(default=True, description="Enable Twitter stream")
    twitter_bearer_token: str = Field(default="", description="Twitter API v2 bearer token")

    # -- Supabase (PostgreSQL) ------------------------------------------------
    supabase_url: str = Field(default="", description="Supabase project URL")
    supabase_key: str = Field(default="", description="Supabase anon/public key")
    supabase_service_key: str = Field(default="", description="Supabase service role key")

    # -- Dashboard ------------------------------------------------------------
    dashboard_enabled: bool = Field(default=True, description="Enable FastAPI dashboard")
    dashboard_port: int = Field(default=8080, description="Dashboard port")
    dashboard_host: str = Field(default="0.0.0.0", description="Dashboard host")

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

    def get_phase(self, bankroll: float) -> Phase:
        """Determine current phase based on bankroll."""
        # Delegate to phase_config.py which is the source of truth
        from chronos.portfolio.phase_config import get_phase_for_bankroll
        return get_phase_for_bankroll(bankroll)

    def get_phase_config(self, phase: Phase) -> dict:
        """Get risk parameters for a phase."""
        # Delegate to phase_config.py which is the source of truth
        from chronos.portfolio.phase_config import PHASE_CONFIGS
        config = PHASE_CONFIGS[phase]
        return {
            "max_position": config.max_position_pct,
            "kelly_fraction": config.kelly_fraction,
            "daily_loss_limit": config.daily_loss_limit_pct,
            "allowed_statuses": config.allowed_statuses,
            "protection_floor_pct": config.protection_floor_pct,
            "max_trades_per_day": config.max_trades_per_day,
        }


def load_chronos_settings() -> ChronosSettings:
    """Load Chronos settings from environment."""
    from pathlib import Path
    env_path = Path(".env")
    if not env_path.exists():
        env_path = Path("config/.env")
    return ChronosSettings(_env_file=str(env_path) if env_path.exists() else None)
