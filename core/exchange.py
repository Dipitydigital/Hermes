"""
Abstract exchange interface — all exchange clients implement this.
Enables multi-exchange trading without coupling strategies to a specific platform.
"""

from abc import ABC, abstractmethod
from typing import Optional
from core.market import Market, OrderBook, Side


class Exchange(ABC):
    """
    Abstract base for all exchange clients (Polymarket, Kalshi, etc.).
    Strategies and the executor interact with this interface,
    never with platform-specific details.
    """

    name: str = "base"

    @abstractmethod
    async def connect(self) -> None:
        """Authenticate and establish connection."""
        ...

    @abstractmethod
    async def disconnect(self) -> None:
        """Clean up connections."""
        ...

    @abstractmethod
    async def get_active_markets(
        self, limit: int = 100, category: str = ""
    ) -> list[Market]:
        """Fetch active markets from the exchange."""
        ...

    @abstractmethod
    async def search_markets(self, query: str, limit: int = 20) -> list[Market]:
        """Search markets by keyword."""
        ...

    @abstractmethod
    async def get_orderbook(self, market_id: str) -> OrderBook:
        """Get the current orderbook for a market/token."""
        ...

    @abstractmethod
    async def get_price(self, market_id: str, side: str = "BUY") -> Optional[float]:
        """Get the best available price for a side."""
        ...

    @abstractmethod
    async def place_order(
        self,
        market_id: str,
        side: Side,
        price: float,
        size: float,
        **kwargs,
    ) -> dict:
        """
        Place an order. Returns dict with order ID on success.
        Price is always decimal (0.01-0.99). Size is always in USD.
        Platform-specific conversions happen inside the client.
        """
        ...

    @abstractmethod
    async def cancel_order(self, order_id: str) -> bool:
        """Cancel a specific order."""
        ...

    @abstractmethod
    async def cancel_all_orders(self) -> bool:
        """Cancel all open orders."""
        ...

    @abstractmethod
    async def get_balance(self) -> float:
        """Get available balance in USD."""
        ...

    async def get_positions(self) -> list[dict]:
        """Get open positions. Override if supported."""
        return []

    def normalize_price(self, raw_price: float) -> float:
        """
        Normalize platform-specific pricing to decimal (0.01-0.99).
        Default: no-op (already decimal). Kalshi overrides this.
        """
        return raw_price
