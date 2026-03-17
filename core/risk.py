"""
Risk management — the most important module in the system.
Handles position sizing (Kelly criterion), daily loss limits,
exposure caps, and trade validation.
"""

import logging
import numpy as np
from datetime import date
from core.market import TradeSignal, Side
from core.db import Database

logger = logging.getLogger("hermes.risk")


class RiskManager:
    """
    Validates trades against risk rules before execution.
    Uses fractional Kelly criterion for position sizing.
    """

    def __init__(self, settings, db: Database):
        self.settings = settings
        self.db = db
        self._daily_paused = False
        self._pause_date: str = ""

    async def validate_trade(self, signal: TradeSignal) -> tuple[bool, str]:
        """
        Check if a trade passes all risk controls.
        Returns (approved, reason).
        """
        # Check 1: Daily loss limit
        if await self._check_daily_loss_limit():
            return False, "Daily loss limit reached — trading paused"

        # Check 2: Minimum confidence
        if signal.confidence < self.settings.min_confidence:
            return False, f"Confidence {signal.confidence:.2f} below minimum {self.settings.min_confidence}"

        # Check 3: Minimum edge
        if abs(signal.edge) < 0.02:
            return False, f"Edge {signal.edge:.3f} too small (min 0.02)"

        # Check 4: Market exposure
        exposure = await self.db.get_market_exposure(signal.market_id)
        max_exposure = self.settings.bankroll * self.settings.max_market_exposure_pct
        if exposure >= max_exposure:
            return False, f"Market exposure ${exposure:.2f} >= limit ${max_exposure:.2f}"

        # Check 5: Reasonable price
        if signal.side == Side.BUY and signal.market_price > 0.98:
            return False, "Price too high (>0.98) — not enough upside"
        if signal.side == Side.BUY and signal.market_price < 0.01:
            return False, "Price suspiciously low (<0.01)"

        # Check 6: Bankroll check
        if self.settings.bankroll < 1.0:
            return False, "Bankroll below $1.00 — cannot trade"

        return True, "Approved"

    def calculate_bet_size(self, signal: TradeSignal) -> float:
        """
        Calculate optimal bet size using fractional Kelly criterion.

        Kelly formula: f* = (bp - q) / b
        Where:
            b = net odds received (payout-to-1)
            p = probability of winning
            q = probability of losing (1 - p)

        We use fractional Kelly (25%) to be conservative with a micro bankroll.
        """
        p = signal.model_probability
        q = 1 - p

        if signal.side == Side.BUY:
            # Buying YES at market_price, pays 1.0 if correct
            b = (1.0 / signal.market_price) - 1  # Net odds
        else:
            # Selling / buying NO
            b = (1.0 / (1 - signal.market_price)) - 1

        if b <= 0:
            return 0.0

        # Full Kelly fraction
        kelly_fraction = (b * p - q) / b

        if kelly_fraction <= 0:
            return 0.0  # Negative Kelly = don't bet

        # Fractional Kelly (25% for micro bankroll safety)
        fraction = 0.25
        adjusted_fraction = kelly_fraction * fraction

        # Apply max bet cap
        max_bet = self.settings.bankroll * self.settings.max_bet_pct
        bet_size = min(
            self.settings.bankroll * adjusted_fraction,
            max_bet,
        )

        # Minimum viable bet ($0.10 to avoid dust trades)
        if bet_size < 0.10:
            return 0.0

        # Round to 2 decimal places (USDC)
        return round(bet_size, 2)

    async def _check_daily_loss_limit(self) -> bool:
        """Check if we've hit the daily loss limit."""
        today = date.today().isoformat()

        # Reset pause if it's a new day
        if self._pause_date != today:
            self._daily_paused = False
            self._pause_date = today

        if self._daily_paused:
            return True

        daily_loss = await self.db.get_today_loss()
        if daily_loss >= self.settings.daily_loss_limit:
            self._daily_paused = True
            self._pause_date = today
            logger.warning(
                f"DAILY LOSS LIMIT HIT: ${daily_loss:.2f} >= "
                f"${self.settings.daily_loss_limit:.2f} — pausing trading"
            )
            return True

        return False

    def update_bankroll(self, new_bankroll: float):
        """Update the bankroll (e.g., after resolved trades)."""
        old = self.settings.bankroll
        self.settings.bankroll = new_bankroll
        logger.info(f"Bankroll updated: ${old:.2f} → ${new_bankroll:.2f}")

    def get_risk_summary(self) -> dict:
        """Current risk parameters."""
        return {
            "bankroll": self.settings.bankroll,
            "max_bet_size": self.settings.max_bet_size,
            "daily_loss_limit": self.settings.daily_loss_limit,
            "max_market_exposure": self.settings.bankroll * self.settings.max_market_exposure_pct,
            "daily_paused": self._daily_paused,
            "kelly_fraction": 0.25,
            "min_confidence": self.settings.min_confidence,
        }
