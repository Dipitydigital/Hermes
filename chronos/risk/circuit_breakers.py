"""
CircuitBreakerManager — multi-layer risk controls for Chronos.

AGGRESSIVE model with milestone-based protection floors.

Implements six circuit breakers:
1. MilestoneFloor - FAILSAFE: Absolute floor based on peak equity milestones
2. DailyLoss - Phase-specific daily loss limit (% of current equity)
3. ConsecutiveLoss - 3 losses → 2hr pause
4. Drawdown - % from peak → reduces size (not full stop)
5. VelocitySpike - >50 articles/min → 5min wait
6. WinRate - Rolling 20-trade <40% → 50% size reduction

The MilestoneFloor is the CRITICAL failsafe that prevents catastrophic loss.
Once equity hits $100k, it can NEVER drop below $90k. Period.
"""

import logging
from datetime import datetime, timezone, timedelta
from typing import Optional, Tuple
from dataclasses import dataclass, field
from collections import deque
from enum import Enum

from chronos.portfolio.phase_config import (
    Phase,
    get_config_for_bankroll,
    get_protection_floor,
    MILESTONE_FLOORS,
)

logger = logging.getLogger("chronos.risk")


class BreakerStatus(str, Enum):
    """Circuit breaker status."""
    OK = "OK"
    TRIPPED = "TRIPPED"
    WARNING = "WARNING"


@dataclass
class BreakerState:
    """State of a single circuit breaker."""
    name: str
    status: BreakerStatus = BreakerStatus.OK
    tripped_at: Optional[datetime] = None
    resume_at: Optional[datetime] = None
    current_value: float = 0.0
    threshold: float = 0.0
    message: str = ""


@dataclass
class TradeOutcome:
    """Record of a trade outcome for win rate tracking."""
    timestamp: datetime
    pnl: float
    is_win: bool


class CircuitBreakerManager:
    """
    Manages multiple circuit breakers for Chronos risk control.

    Each breaker can:
    - Trip (stop trading temporarily or permanently)
    - Warn (reduce position sizes)
    - Reset after cooldown

    Usage:
        breakers = CircuitBreakerManager(settings)
        can_trade, reason, size_mult = await breakers.check_all(bankroll, velocity)
        if not can_trade:
            # Trading paused: reason explains why
        else:
            # Apply size_mult to position sizes
    """

    def __init__(self, settings=None):
        if settings is None:
            from chronos.config import load_chronos_settings
            settings = load_chronos_settings()
        self.settings = settings

        # Breaker states
        self._breakers: dict[str, BreakerState] = {
            "milestone_floor": BreakerState(name="MilestoneFloor"),  # CRITICAL FAILSAFE
            "daily_loss": BreakerState(name="DailyLoss"),
            "consecutive_loss": BreakerState(name="ConsecutiveLoss"),
            "drawdown": BreakerState(name="Drawdown"),
            "velocity_spike": BreakerState(name="VelocitySpike"),
            "win_rate": BreakerState(name="WinRate"),
        }

        # State tracking
        self._peak_bankroll: float = 0.0
        self._highest_milestone: float = 0.0  # Highest milestone reached
        self._daily_start_bankroll: float = 0.0
        self._daily_pnl: float = 0.0
        self._consecutive_losses: int = 0
        self._trade_history: deque[TradeOutcome] = deque(
            maxlen=self.settings.chronos_win_rate_window
        )
        self._last_day: Optional[str] = None

    def initialize(self, bankroll: float):
        """Initialize with starting bankroll."""
        self._peak_bankroll = bankroll
        self._daily_start_bankroll = bankroll
        self._last_day = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        # Track highest milestone reached
        self._highest_milestone = 0.0
        for milestone in sorted(MILESTONE_FLOORS.keys()):
            if bankroll >= milestone:
                self._highest_milestone = milestone

        floor = get_protection_floor(bankroll)
        logger.info(
            f"Circuit breakers initialized: bankroll=${bankroll:.2f}, "
            f"milestone=${self._highest_milestone:.0f}, floor=${floor:.0f}"
        )

    def record_trade(self, pnl: float, bankroll: float):
        """Record a completed trade for tracking."""
        now = datetime.now(timezone.utc)
        today = now.strftime("%Y-%m-%d")

        # Reset daily tracking on new day
        if today != self._last_day:
            self._daily_start_bankroll = bankroll - pnl  # Pre-trade bankroll
            self._daily_pnl = pnl
            self._last_day = today
            logger.info(f"New day: reset daily tracking, starting bankroll=${self._daily_start_bankroll:.2f}")
        else:
            self._daily_pnl += pnl

        # Update peak
        if bankroll > self._peak_bankroll:
            self._peak_bankroll = bankroll

            # Check if we reached a new milestone
            for milestone in sorted(MILESTONE_FLOORS.keys()):
                if bankroll >= milestone and milestone > self._highest_milestone:
                    self._highest_milestone = milestone
                    floor = MILESTONE_FLOORS[milestone]
                    logger.info(
                        f"🎯 NEW MILESTONE: ${milestone:,.0f} reached! "
                        f"Protection floor now ${floor:,.0f}"
                    )

        # Track win/loss
        is_win = pnl > 0
        self._trade_history.append(TradeOutcome(
            timestamp=now,
            pnl=pnl,
            is_win=is_win,
        ))

        # Update consecutive losses
        if is_win:
            self._consecutive_losses = 0
        else:
            self._consecutive_losses += 1

        logger.debug(
            f"Trade recorded: pnl=${pnl:.2f}, daily=${self._daily_pnl:.2f}, "
            f"consecutive_losses={self._consecutive_losses}"
        )

    async def check_all(
        self,
        bankroll: float,
        velocity: float = 0.0,
    ) -> Tuple[bool, str, float]:
        """
        Check all circuit breakers.

        Args:
            bankroll: Current bankroll
            velocity: Current headline velocity (headlines/minute)

        Returns:
            (can_trade, reason, size_multiplier)
            - can_trade: False if any breaker has tripped
            - reason: Explanation of any issues
            - size_multiplier: 1.0 normally, <1.0 if size reduction advised
        """
        now = datetime.now(timezone.utc)
        size_mult = 1.0
        warnings = []

        # Get phase config for dynamic thresholds
        phase_config = get_config_for_bankroll(bankroll)

        # 0. MILESTONE FLOOR CHECK - CRITICAL FAILSAFE (checked first!)
        protection_floor = get_protection_floor(self._peak_bankroll)
        self._breakers["milestone_floor"].current_value = bankroll
        self._breakers["milestone_floor"].threshold = protection_floor

        if protection_floor > 0 and bankroll <= protection_floor:
            self._breakers["milestone_floor"].status = BreakerStatus.TRIPPED
            self._breakers["milestone_floor"].message = (
                f"🛑 FAILSAFE TRIGGERED: Bankroll ${bankroll:,.2f} at/below "
                f"protection floor ${protection_floor:,.0f}. FULL STOP until manual review."
            )
            logger.critical(self._breakers["milestone_floor"].message)
            return False, self._breakers["milestone_floor"].message, 0.0
        else:
            self._breakers["milestone_floor"].status = BreakerStatus.OK
            # Warn if approaching floor (within 5%)
            if protection_floor > 0:
                buffer = (bankroll - protection_floor) / protection_floor
                if buffer < 0.05:
                    self._breakers["milestone_floor"].status = BreakerStatus.WARNING
                    warnings.append(
                        f"⚠️ Approaching floor: ${bankroll:,.0f} is {buffer:.1%} above ${protection_floor:,.0f}"
                    )

        # 1. Daily Loss Breaker
        daily_loss_limit = self._daily_start_bankroll * phase_config.daily_loss_limit
        daily_loss_pct = abs(self._daily_pnl) / self._daily_start_bankroll if self._daily_start_bankroll > 0 else 0

        self._breakers["daily_loss"].current_value = daily_loss_pct
        self._breakers["daily_loss"].threshold = phase_config.daily_loss_limit

        if self._daily_pnl < 0 and abs(self._daily_pnl) >= daily_loss_limit:
            self._breakers["daily_loss"].status = BreakerStatus.TRIPPED
            self._breakers["daily_loss"].message = (
                f"Daily loss ${abs(self._daily_pnl):.2f} exceeds "
                f"{phase_config.daily_loss_limit:.0%} limit (${daily_loss_limit:.2f})"
            )
            return False, self._breakers["daily_loss"].message, 0.0

        # 2. Consecutive Loss Breaker
        limit = self.settings.chronos_consecutive_loss_limit
        self._breakers["consecutive_loss"].current_value = self._consecutive_losses
        self._breakers["consecutive_loss"].threshold = limit

        if self._consecutive_losses >= limit:
            breaker = self._breakers["consecutive_loss"]
            if breaker.status != BreakerStatus.TRIPPED:
                breaker.status = BreakerStatus.TRIPPED
                breaker.tripped_at = now
                breaker.resume_at = now + timedelta(hours=2)
                breaker.message = f"{self._consecutive_losses} consecutive losses, 2hr pause"
                logger.warning(breaker.message)

            if breaker.resume_at and now < breaker.resume_at:
                remaining = (breaker.resume_at - now).total_seconds() / 60
                return False, f"{breaker.message} ({remaining:.0f}min remaining)", 0.0
            else:
                # Reset after cooldown
                breaker.status = BreakerStatus.OK
                breaker.tripped_at = None
                breaker.resume_at = None
                self._consecutive_losses = 0

        # 3. Drawdown Breaker (WARNING only - milestone floor is the hard stop)
        drawdown_limit = self.settings.chronos_drawdown_limit
        drawdown = (self._peak_bankroll - bankroll) / self._peak_bankroll if self._peak_bankroll > 0 else 0

        self._breakers["drawdown"].current_value = drawdown
        self._breakers["drawdown"].threshold = drawdown_limit

        if drawdown >= drawdown_limit:
            # In aggressive mode: reduce size, don't stop completely
            # The milestone floor is the only hard stop
            self._breakers["drawdown"].status = BreakerStatus.WARNING
            self._breakers["drawdown"].message = (
                f"Drawdown {drawdown:.1%} from peak ${self._peak_bankroll:,.0f} "
                f"exceeds {drawdown_limit:.0%} - reducing size 50%"
            )
            size_mult *= 0.5
            warnings.append(self._breakers["drawdown"].message)
            logger.warning(self._breakers["drawdown"].message)
        elif drawdown >= drawdown_limit * 0.7:
            # Early warning at 70% of limit
            self._breakers["drawdown"].status = BreakerStatus.WARNING
            warnings.append(f"Drawdown {drawdown:.1%} approaching limit")

        # 4. Velocity Spike Breaker
        velocity_threshold = self.settings.chronos_velocity_spike_threshold
        self._breakers["velocity_spike"].current_value = velocity
        self._breakers["velocity_spike"].threshold = velocity_threshold

        if velocity > velocity_threshold:
            breaker = self._breakers["velocity_spike"]
            if breaker.status != BreakerStatus.TRIPPED:
                breaker.status = BreakerStatus.TRIPPED
                breaker.tripped_at = now
                pause_seconds = self.settings.chronos_velocity_pause_seconds
                breaker.resume_at = now + timedelta(seconds=pause_seconds)
                breaker.message = f"Velocity spike: {velocity:.0f}/min > {velocity_threshold}, pausing {pause_seconds}s"
                logger.warning(breaker.message)

            if breaker.resume_at and now < breaker.resume_at:
                remaining = (breaker.resume_at - now).total_seconds()
                return False, f"{breaker.message} ({remaining:.0f}s remaining)", 0.0
            else:
                breaker.status = BreakerStatus.OK
                breaker.tripped_at = None
                breaker.resume_at = None

        # 5. Win Rate Warning (reduces size, doesn't stop trading)
        if len(self._trade_history) >= 10:  # Need minimum history
            wins = sum(1 for t in self._trade_history if t.is_win)
            win_rate = wins / len(self._trade_history)
            min_rate = self.settings.chronos_win_rate_min

            self._breakers["win_rate"].current_value = win_rate
            self._breakers["win_rate"].threshold = min_rate

            if win_rate < min_rate:
                self._breakers["win_rate"].status = BreakerStatus.WARNING
                self._breakers["win_rate"].message = (
                    f"Win rate {win_rate:.0%} < {min_rate:.0%} threshold, "
                    f"reducing position sizes by 50%"
                )
                size_mult = 0.5
                warnings.append(self._breakers["win_rate"].message)
            else:
                self._breakers["win_rate"].status = BreakerStatus.OK

        # All OK
        reason = "; ".join(warnings) if warnings else "All circuit breakers OK"
        return True, reason, size_mult

    def get_status(self) -> dict:
        """Get status of all circuit breakers."""
        return {
            name: {
                "status": b.status.value,
                "current": b.current_value,
                "threshold": b.threshold,
                "message": b.message,
                "tripped_at": b.tripped_at.isoformat() if b.tripped_at else None,
                "resume_at": b.resume_at.isoformat() if b.resume_at else None,
            }
            for name, b in self._breakers.items()
        }

    def get_summary(self) -> dict:
        """Get summary for dashboard display."""
        tripped = [name for name, b in self._breakers.items() if b.status == BreakerStatus.TRIPPED]
        warnings = [name for name, b in self._breakers.items() if b.status == BreakerStatus.WARNING]
        protection_floor = get_protection_floor(self._peak_bankroll)

        return {
            "all_ok": len(tripped) == 0,
            "tripped": tripped,
            "warnings": warnings,
            "peak_bankroll": self._peak_bankroll,
            "highest_milestone": self._highest_milestone,
            "protection_floor": protection_floor,
            "floor_buffer": (self._breakers["milestone_floor"].current_value - protection_floor) if protection_floor > 0 else None,
            "daily_pnl": self._daily_pnl,
            "consecutive_losses": self._consecutive_losses,
            "win_rate": self._calculate_win_rate(),
        }

    def _calculate_win_rate(self) -> Optional[float]:
        """Calculate current win rate."""
        if len(self._trade_history) < 5:
            return None
        wins = sum(1 for t in self._trade_history if t.is_win)
        return wins / len(self._trade_history)

    def reset_daily(self, bankroll: float):
        """Reset daily tracking (called at day boundary)."""
        self._daily_start_bankroll = bankroll
        self._daily_pnl = 0.0
        self._last_day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        logger.info(f"Daily reset: starting bankroll=${bankroll:.2f}")

    def reset_all(self, bankroll: float, preserve_milestones: bool = True):
        """
        Reset all circuit breakers (for testing/restart).

        Args:
            bankroll: New bankroll value
            preserve_milestones: If True, keep milestone protections (default)
                                If False, reset milestones too (for testing only)
        """
        old_milestone = self._highest_milestone
        self.initialize(bankroll)

        if preserve_milestones and old_milestone > self._highest_milestone:
            # Preserve higher milestone from before reset
            self._highest_milestone = old_milestone
            logger.info(f"Preserved milestone ${old_milestone:,.0f}")

        self._consecutive_losses = 0
        self._trade_history.clear()
        for b in self._breakers.values():
            b.status = BreakerStatus.OK
            b.tripped_at = None
            b.resume_at = None
            b.message = ""
        logger.info(f"All circuit breakers reset, milestone=${self._highest_milestone:,.0f}")
