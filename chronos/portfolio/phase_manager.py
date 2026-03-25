"""
PhaseManager — wraps RiskManager with phase-aware position sizing.

AGGRESSIVE model targeting $500k/year withdrawable profit through:
- High Kelly fractions (50-75%)
- Large position sizes (30-80%)
- High trade volume (15-25/day)
- Milestone-based protection floors as failsafe

Manages portfolio phase transitions and adjusts risk parameters
based on current bankroll level.
"""

import logging
from datetime import datetime, timezone
from typing import Optional, Tuple, List
from dataclasses import dataclass

from chronos.portfolio.phase_config import (
    Phase,
    OutcomeStatus,
    PhaseConfig,
    PHASE_CONFIGS,
    MILESTONE_FLOORS,
    get_phase_for_bankroll,
    get_config_for_bankroll,
    get_phase_progress,
    get_protection_floor,
    calculate_withdrawal_capacity,
)
from chronos.risk.circuit_breakers import CircuitBreakerManager
from chronos.nlp.signals import ChronosSignal

logger = logging.getLogger("chronos.portfolio")


@dataclass
class PhaseTransition:
    """Record of a phase transition."""
    timestamp: datetime
    from_phase: Phase
    to_phase: Phase
    bankroll: float
    reason: str


class PhaseManager:
    """
    Manages portfolio phases and phase-aware risk controls.

    Wraps the base RiskManager with:
    - Phase-based position sizing
    - Phase-based signal filtering
    - Automatic phase transitions
    - Circuit breaker integration
    """

    def __init__(self, settings=None, initial_bankroll: float = 50.0):
        if settings is None:
            from chronos.config import load_chronos_settings
            settings = load_chronos_settings()
        self.settings = settings

        # Current state
        self._bankroll = initial_bankroll
        self._peak_bankroll = initial_bankroll
        self._current_phase = get_phase_for_bankroll(initial_bankroll)
        self._phase_config = PHASE_CONFIGS[self._current_phase]

        # Circuit breakers
        self._circuit_breakers = CircuitBreakerManager(settings)
        self._circuit_breakers.initialize(initial_bankroll)

        # History
        self._transitions: List[PhaseTransition] = []

        # Protection floor
        self._protection_floor = get_protection_floor(initial_bankroll)

        logger.info(
            f"PhaseManager initialized: ${initial_bankroll:.2f} → {self._current_phase.value} "
            f"(floor=${self._protection_floor:.0f})"
        )

    @property
    def phase(self) -> Phase:
        """Current portfolio phase."""
        return self._current_phase

    @property
    def phase_config(self) -> PhaseConfig:
        """Current phase configuration."""
        return self._phase_config

    @property
    def bankroll(self) -> float:
        """Current bankroll."""
        return self._bankroll

    def update_bankroll(self, new_bankroll: float, pnl: float = 0.0):
        """
        Update bankroll and check for phase transition.

        Args:
            new_bankroll: New bankroll value
            pnl: PnL from last trade (for circuit breaker tracking)
        """
        old_bankroll = self._bankroll
        self._bankroll = new_bankroll

        # Update peak and protection floor
        if new_bankroll > self._peak_bankroll:
            self._peak_bankroll = new_bankroll
            new_floor = get_protection_floor(new_bankroll)
            if new_floor > self._protection_floor:
                logger.info(
                    f"🎯 Protection floor increased: ${self._protection_floor:.0f} → ${new_floor:.0f}"
                )
                self._protection_floor = new_floor

        # Record trade for circuit breakers
        if pnl != 0:
            self._circuit_breakers.record_trade(pnl, new_bankroll)

        # Check for phase transition
        new_phase = get_phase_for_bankroll(new_bankroll)
        if new_phase != self._current_phase:
            self._transition_to(new_phase, f"Bankroll ${old_bankroll:.2f} → ${new_bankroll:.2f}")

    def _transition_to(self, new_phase: Phase, reason: str):
        """Execute phase transition."""
        old_phase = self._current_phase

        transition = PhaseTransition(
            timestamp=datetime.now(timezone.utc),
            from_phase=old_phase,
            to_phase=new_phase,
            bankroll=self._bankroll,
            reason=reason,
        )
        self._transitions.append(transition)

        self._current_phase = new_phase
        self._phase_config = PHASE_CONFIGS[new_phase]

        logger.info(
            f"Phase transition: {old_phase.value} → {new_phase.value} "
            f"(bankroll=${self._bankroll:.2f})"
        )

    def is_signal_allowed(self, signal: ChronosSignal) -> Tuple[bool, str]:
        """
        Check if a signal is allowed in the current phase.

        Returns:
            (allowed, reason)
        """
        # Check outcome status
        if signal.outcome_status not in self._phase_config.allowed_statuses:
            return False, (
                f"Signal status {signal.outcome_status.value} not allowed in "
                f"{self._current_phase.value} phase"
            )

        return True, "Signal allowed"

    async def validate_trade(
        self,
        signal: ChronosSignal,
        velocity: float = 0.0,
    ) -> Tuple[bool, str, float]:
        """
        Validate a trade against phase rules and circuit breakers.

        Args:
            signal: Trade signal to validate
            velocity: Current headline velocity

        Returns:
            (approved, reason, position_size)
        """
        # Check signal is allowed
        allowed, reason = self.is_signal_allowed(signal)
        if not allowed:
            return False, reason, 0.0

        # Check circuit breakers
        can_trade, breaker_reason, size_mult = await self._circuit_breakers.check_all(
            self._bankroll, velocity
        )
        if not can_trade:
            return False, breaker_reason, 0.0

        # Calculate position size
        position_size = self._calculate_position_size(signal, size_mult)

        if position_size < 0.10:  # Minimum viable position
            return False, f"Position size ${position_size:.2f} below minimum", 0.0

        return True, "Trade approved", position_size

    def _calculate_position_size(
        self,
        signal: ChronosSignal,
        size_mult: float = 1.0,
    ) -> float:
        """
        Calculate position size using phase-aware Kelly criterion.

        Formula:
        kelly = (bp - q) / b
        where:
            b = net odds = (1/price) - 1
            p = model probability
            q = 1 - p

        Position = bankroll * kelly * kelly_fraction * urgency_mult * size_mult
        Capped at max_position_pct of bankroll.
        """
        p = signal.model_probability
        q = 1 - p
        price = signal.market_price

        if price <= 0 or price >= 1:
            return 0.0

        # Calculate odds based on side
        if signal.side == "BUY":
            b = (1 / price) - 1  # Buying YES
        else:
            b = (1 / (1 - price)) - 1  # Buying NO (selling YES)

        if b <= 0:
            return 0.0

        # Kelly formula
        kelly = (b * p - q) / b

        if kelly <= 0:
            return 0.0

        # Apply phase Kelly fraction
        adjusted_kelly = kelly * self._phase_config.kelly_fraction

        # Apply urgency multiplier
        urgency_mult = signal.urgency_multiplier

        # Apply circuit breaker size multiplier
        adjusted_kelly *= size_mult * urgency_mult

        # Calculate position
        position = self._bankroll * adjusted_kelly

        # Cap at max position
        max_position = self._bankroll * self._phase_config.max_position_pct
        position = min(position, max_position)

        return max(0.0, position)

    def get_kelly_fraction(self) -> float:
        """Get current phase's Kelly fraction."""
        return self._phase_config.kelly_fraction

    def get_max_position(self) -> float:
        """Get maximum position size for current phase."""
        return self._bankroll * self._phase_config.max_position_pct

    def get_progress(self) -> dict:
        """Get phase progress information."""
        return get_phase_progress(self._bankroll)

    def get_status(self) -> dict:
        """Get full phase manager status."""
        progress = self.get_progress()
        breakers = self._circuit_breakers.get_summary()

        return {
            "phase": self._current_phase.value,
            "bankroll": self._bankroll,
            "peak_bankroll": self._peak_bankroll,
            "protection_floor": self._protection_floor,
            "floor_buffer": self.floor_buffer,
            "progress": progress,
            "config": {
                "max_position_pct": self._phase_config.max_position_pct,
                "kelly_fraction": self._phase_config.kelly_fraction,
                "daily_loss_limit_pct": self._phase_config.daily_loss_limit_pct,
                "max_trades_per_day": self._phase_config.max_trades_per_day,
                "protection_floor_pct": self._phase_config.protection_floor_pct,
                "allowed_statuses": [s.value for s in self._phase_config.allowed_statuses],
            },
            "circuit_breakers": breakers,
            "transitions": len(self._transitions),
        }

    def get_transitions(self) -> List[dict]:
        """Get phase transition history."""
        return [
            {
                "timestamp": t.timestamp.isoformat(),
                "from_phase": t.from_phase.value,
                "to_phase": t.to_phase.value,
                "bankroll": t.bankroll,
                "reason": t.reason,
            }
            for t in self._transitions
        ]

    def reset_day(self):
        """Reset daily tracking (call at day boundary)."""
        self._circuit_breakers.reset_daily(self._bankroll)

    @property
    def protection_floor(self) -> float:
        """Get current protection floor (failsafe minimum)."""
        return self._protection_floor

    @property
    def peak_bankroll(self) -> float:
        """Get peak bankroll (high water mark)."""
        return self._peak_bankroll

    @property
    def floor_buffer(self) -> float:
        """Get buffer above protection floor."""
        return self._bankroll - self._protection_floor

    @property
    def floor_buffer_pct(self) -> float:
        """Get buffer above protection floor as percentage."""
        if self._protection_floor <= 0:
            return float("inf")
        return (self._bankroll - self._protection_floor) / self._protection_floor

    def get_withdrawal_capacity(self, monthly_return_pct: float = 0.30) -> dict:
        """
        Calculate sustainable withdrawal capacity for $500k/year target.

        Args:
            monthly_return_pct: Expected monthly return (default 30%)

        Returns:
            Dict with monthly/annual withdrawal projections
        """
        return calculate_withdrawal_capacity(self._bankroll, monthly_return_pct)

    def get_protection_status(self) -> dict:
        """Get protection floor status."""
        return {
            "peak_bankroll": self._peak_bankroll,
            "protection_floor": self._protection_floor,
            "current_bankroll": self._bankroll,
            "buffer": self.floor_buffer,
            "buffer_pct": self.floor_buffer_pct if self._protection_floor > 0 else None,
            "next_milestone": self._get_next_milestone(),
            "milestones_reached": [
                m for m in MILESTONE_FLOORS.keys() if self._peak_bankroll >= m
            ],
        }

    def _get_next_milestone(self) -> Optional[dict]:
        """Get next milestone to reach."""
        for milestone, floor in sorted(MILESTONE_FLOORS.items()):
            if self._peak_bankroll < milestone:
                return {
                    "target": milestone,
                    "floor_unlocks": floor,
                    "remaining": milestone - self._bankroll,
                    "progress": self._bankroll / milestone,
                }
        return None  # All milestones reached

    def get_full_status(self) -> dict:
        """Get comprehensive status including protection and withdrawal info."""
        base_status = self.get_status()
        protection = self.get_protection_status()
        withdrawal = self.get_withdrawal_capacity()

        return {
            **base_status,
            "protection": protection,
            "withdrawal": withdrawal,
            "aggressive_model": {
                "target_annual_withdrawal": 500000,
                "description": self._phase_config.description,
            },
        }
