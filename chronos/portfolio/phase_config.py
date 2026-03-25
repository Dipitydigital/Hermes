"""
Phase configuration — AGGRESSIVE risk parameters for maximum compounding.

Target: $500k/year withdrawable profit
Strategy: High-volume small trades with aggressive position sizing
Protection: Dynamic floors based on high water mark to protect gains
"""

from dataclasses import dataclass
from typing import List
from enum import Enum


class Phase(str, Enum):
    """Portfolio growth phases - no caps, just scaling risk management."""
    SEED = "SEED"           # $50-$1,000: Maximum aggression
    GROWTH = "GROWTH"       # $1,000-$10,000: High aggression
    SCALE = "SCALE"         # $10,000-$100,000: Scale up volume
    HARVEST = "HARVEST"     # $100,000+: Maintain + withdraw profits


class OutcomeStatus(str, Enum):
    """NLP classification of event certainty."""
    CONFIRMED = "CONFIRMED"
    HIGHLY_LIKELY = "HIGHLY_LIKELY"
    LIKELY = "LIKELY"
    UNCERTAIN = "UNCERTAIN"
    UNLIKELY = "UNLIKELY"


class EventType(str, Enum):
    """Categories of market-moving events."""
    ECONOMIC_DATA = "ECONOMIC_DATA"
    CENTRAL_BANK = "CENTRAL_BANK"
    GEOPOLITICAL = "GEOPOLITICAL"
    CORPORATE = "CORPORATE"
    REGULATORY = "REGULATORY"
    NATURAL_DISASTER = "NATURAL_DISASTER"
    POLITICAL = "POLITICAL"
    SPORTS = "SPORTS"
    CRYPTO = "CRYPTO"
    OTHER = "OTHER"


class TemporalUrgency(str, Enum):
    """How quickly the market will react."""
    IMMEDIATE = "IMMEDIATE"      # Seconds to minutes
    SHORT_TERM = "SHORT_TERM"    # Hours
    MEDIUM_TERM = "MEDIUM_TERM"  # Days
    LONG_TERM = "LONG_TERM"      # Weeks+


@dataclass
class PhaseConfig:
    """Risk configuration for a portfolio phase."""
    phase: Phase
    min_bankroll: float
    max_bankroll: float
    max_position_pct: float      # Maximum single position as % of bankroll
    kelly_fraction: float        # Fraction of Kelly criterion (aggressive)
    daily_loss_limit_pct: float  # Daily loss limit as % of CURRENT equity
    max_trades_per_day: int      # Target trade volume
    allowed_statuses: List[OutcomeStatus]
    protection_floor_pct: float  # % of peak equity to protect (failsafe)
    description: str = ""


# AGGRESSIVE Phase Configuration
# No arbitrary caps - phases are about risk scaling, not limiting growth
PHASE_CONFIGS = {
    Phase.SEED: PhaseConfig(
        phase=Phase.SEED,
        min_bankroll=0.0,
        max_bankroll=1000.0,
        max_position_pct=0.80,      # 80% max position - very aggressive
        kelly_fraction=0.75,         # 75% Kelly - high conviction bets
        daily_loss_limit_pct=0.30,   # Can lose 30% in a day (rebuilding is easy at low amounts)
        max_trades_per_day=25,       # High volume
        allowed_statuses=[OutcomeStatus.CONFIRMED, OutcomeStatus.HIGHLY_LIKELY],
        protection_floor_pct=0.0,    # No floor at seed stage - full send
        description="Maximum aggression - small bankroll, high risk tolerance",
    ),
    Phase.GROWTH: PhaseConfig(
        phase=Phase.GROWTH,
        min_bankroll=1000.0,
        max_bankroll=10000.0,
        max_position_pct=0.60,      # 60% max position
        kelly_fraction=0.65,         # 65% Kelly
        daily_loss_limit_pct=0.20,   # 20% daily loss limit
        max_trades_per_day=20,
        allowed_statuses=[OutcomeStatus.CONFIRMED, OutcomeStatus.HIGHLY_LIKELY, OutcomeStatus.LIKELY],
        protection_floor_pct=0.70,   # Protect 70% of peak (can't drop below $700 if peak was $1k)
        description="Aggressive growth - building toward scale",
    ),
    Phase.SCALE: PhaseConfig(
        phase=Phase.SCALE,
        min_bankroll=10000.0,
        max_bankroll=100000.0,
        max_position_pct=0.40,      # 40% max position (still aggressive at this size)
        kelly_fraction=0.55,         # 55% Kelly
        daily_loss_limit_pct=0.15,   # 15% daily loss limit
        max_trades_per_day=15,
        allowed_statuses=[OutcomeStatus.CONFIRMED, OutcomeStatus.HIGHLY_LIKELY, OutcomeStatus.LIKELY],
        protection_floor_pct=0.80,   # Protect 80% of peak ($8k floor if peak was $10k)
        description="Scaling up - protect gains while growing",
    ),
    Phase.HARVEST: PhaseConfig(
        phase=Phase.HARVEST,
        min_bankroll=100000.0,
        max_bankroll=float("inf"),
        max_position_pct=0.30,      # 30% max position (still aggressive for size)
        kelly_fraction=0.50,         # 50% Kelly
        daily_loss_limit_pct=0.10,   # 10% daily loss limit
        max_trades_per_day=15,
        allowed_statuses=[OutcomeStatus.CONFIRMED, OutcomeStatus.HIGHLY_LIKELY, OutcomeStatus.LIKELY],
        protection_floor_pct=0.90,   # Protect 90% of peak - CRITICAL at this level
        description="Harvest phase - maintain + withdraw monthly profits",
    ),
}


# Milestone protection floors (failsafe)
# Once equity reaches these levels, set absolute floors that trigger full halt
MILESTONE_FLOORS = {
    1000: 700,       # Hit $1k → never drop below $700
    5000: 4000,      # Hit $5k → never drop below $4k
    10000: 8500,     # Hit $10k → never drop below $8.5k
    25000: 22000,    # Hit $25k → never drop below $22k
    50000: 45000,    # Hit $50k → never drop below $45k
    100000: 90000,   # Hit $100k → never drop below $90k
    200000: 185000,  # Hit $200k → never drop below $185k
    500000: 475000,  # Hit $500k → never drop below $475k
}


def get_phase_for_bankroll(bankroll: float) -> Phase:
    """Determine the appropriate phase for a given bankroll."""
    if bankroll < 1000.0:
        return Phase.SEED
    elif bankroll < 10000.0:
        return Phase.GROWTH
    elif bankroll < 100000.0:
        return Phase.SCALE
    return Phase.HARVEST


def get_config_for_bankroll(bankroll: float) -> PhaseConfig:
    """Get the phase configuration for a given bankroll."""
    phase = get_phase_for_bankroll(bankroll)
    return PHASE_CONFIGS[phase]


def get_protection_floor(peak_equity: float) -> float:
    """
    Get the absolute floor based on highest milestone reached.
    This is the FAILSAFE - equity cannot drop below this level.
    """
    floor = 0.0
    for milestone, milestone_floor in sorted(MILESTONE_FLOORS.items()):
        if peak_equity >= milestone:
            floor = milestone_floor
    return floor


def is_status_allowed(status: OutcomeStatus, bankroll: float) -> bool:
    """Check if a given outcome status is tradeable at current bankroll."""
    config = get_config_for_bankroll(bankroll)
    return status in config.allowed_statuses


def get_phase_progress(bankroll: float) -> dict:
    """Get progress within current phase."""
    phase = get_phase_for_bankroll(bankroll)
    config = PHASE_CONFIGS[phase]

    if config.max_bankroll == float("inf"):
        phase_progress = 1.0
        to_next_phase = None
    else:
        range_size = config.max_bankroll - config.min_bankroll
        current_in_range = bankroll - config.min_bankroll
        phase_progress = min(1.0, current_in_range / range_size)
        to_next_phase = config.max_bankroll - bankroll

    return {
        "phase": phase.value,
        "bankroll": bankroll,
        "min_bankroll": config.min_bankroll,
        "max_bankroll": config.max_bankroll if config.max_bankroll != float("inf") else None,
        "phase_progress": phase_progress,
        "to_next_phase": to_next_phase,
        "max_position_pct": config.max_position_pct,
        "kelly_fraction": config.kelly_fraction,
        "daily_loss_limit_pct": config.daily_loss_limit_pct,
        "max_trades_per_day": config.max_trades_per_day,
        "protection_floor_pct": config.protection_floor_pct,
    }


def calculate_withdrawal_capacity(bankroll: float, monthly_return_pct: float = 0.30) -> dict:
    """
    Calculate sustainable monthly withdrawal to hit $500k/year target.

    Strategy: Once in HARVEST phase ($100k+), withdraw 50% of monthly gains
    while letting the other 50% compound.
    """
    if bankroll < 100000:
        return {
            "monthly_withdrawal": 0,
            "annual_projection": 0,
            "message": f"Build to $100k first. Current: ${bankroll:,.0f}"
        }

    # Expected monthly gains
    monthly_gain = bankroll * monthly_return_pct

    # Withdraw 50% of gains, compound 50%
    monthly_withdrawal = monthly_gain * 0.50
    annual_withdrawal = monthly_withdrawal * 12

    # Project growth with 50% reinvestment
    months_to_500k_annual = 0
    projected_bankroll = bankroll
    while annual_withdrawal < 500000 and months_to_500k_annual < 24:
        projected_bankroll *= (1 + monthly_return_pct * 0.50)  # 50% compounds
        monthly_gain = projected_bankroll * monthly_return_pct
        monthly_withdrawal = monthly_gain * 0.50
        annual_withdrawal = monthly_withdrawal * 12
        months_to_500k_annual += 1

    return {
        "monthly_withdrawal": monthly_withdrawal,
        "annual_projection": annual_withdrawal,
        "bankroll_for_500k_annual": 500000 / (monthly_return_pct * 0.50 * 12),  # ~$278k needed
        "months_to_target": months_to_500k_annual if annual_withdrawal >= 500000 else None,
        "message": f"Current pace: ${annual_withdrawal:,.0f}/year withdrawable"
    }
