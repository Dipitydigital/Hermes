"""
Base strategy interface — all trading strategies implement this.
"""

from abc import ABC, abstractmethod
from typing import Optional
from core.market import TradeSignal, Market


class BaseStrategy(ABC):
    """
    Abstract base for all Hermes trading strategies.
    Each strategy:
    1. Scans for opportunities (scan)
    2. Evaluates a specific market (evaluate)
    3. Produces TradeSignals for the executor

    The `client` parameter is the primary exchange client for the strategy.
    Multi-exchange strategies can have additional clients injected via
    set_kalshi_client() / set_poly_client() methods.
    """

    name: str = "base"
    description: str = ""

    def __init__(self, client, settings):
        self.client = client
        self.settings = settings
        self._active = True
        self._signals_generated = 0

    @abstractmethod
    async def scan(self) -> list[TradeSignal]:
        """
        Scan for trading opportunities.
        Returns a list of TradeSignals ranked by confidence.
        Called on each tick of the main loop.
        """
        ...

    @abstractmethod
    async def evaluate(self, market: Market) -> Optional[TradeSignal]:
        """
        Evaluate a specific market for this strategy.
        Returns a TradeSignal if an opportunity exists, None otherwise.
        """
        ...

    async def on_market_update(self, data: dict):
        """Handle real-time market data updates (WebSocket)."""
        pass

    def activate(self):
        self._active = True

    def deactivate(self):
        self._active = False

    @property
    def is_active(self) -> bool:
        return self._active

    @property
    def signals_generated(self) -> int:
        return self._signals_generated

    def __repr__(self):
        status = "active" if self._active else "inactive"
        return f"<{self.name} strategy [{status}] signals={self._signals_generated}>"
