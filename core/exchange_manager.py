"""
Exchange manager — coordinates multiple exchange clients.
Provides unified market access and routes orders to the correct platform.
"""

import logging
from typing import Optional

from core.exchange import Exchange
from core.market import Market, OrderBook, Side

logger = logging.getLogger("hermes.exchange_manager")


class ExchangeManager:
    """
    Holds all active exchange clients and provides unified access.

    Usage:
        mgr = ExchangeManager()
        mgr.register(polymarket_client)
        mgr.register(kalshi_client)
        all_markets = await mgr.get_all_markets()
    """

    def __init__(self):
        self._exchanges: dict[str, Exchange] = {}

    def register(self, exchange: Exchange):
        """Register an exchange client."""
        self._exchanges[exchange.name] = exchange
        logger.info(f"Registered exchange: {exchange.name}")

    def get(self, name: str) -> Optional[Exchange]:
        """Get a specific exchange client by name."""
        return self._exchanges.get(name)

    @property
    def exchanges(self) -> dict[str, Exchange]:
        return self._exchanges

    async def connect_all(self) -> dict[str, bool]:
        """Connect to all registered exchanges. Returns success map."""
        results = {}
        for name, exchange in self._exchanges.items():
            try:
                await exchange.connect()
                results[name] = True
            except Exception as e:
                logger.warning(f"Failed to connect to {name}: {e}")
                results[name] = False
        return results

    async def disconnect_all(self):
        """Disconnect from all exchanges."""
        for name, exchange in self._exchanges.items():
            try:
                await exchange.disconnect()
            except Exception as e:
                logger.warning(f"Error disconnecting {name}: {e}")

    async def get_all_markets(self, limit: int = 100) -> list[Market]:
        """Fetch active markets from all connected exchanges."""
        all_markets = []
        for name, exchange in self._exchanges.items():
            try:
                markets = await exchange.get_active_markets(limit=limit)
                all_markets.extend(markets)
            except Exception as e:
                logger.error(f"Failed to fetch markets from {name}: {e}")
        return all_markets

    async def search_all(self, query: str, limit: int = 20) -> list[Market]:
        """Search markets across all exchanges."""
        results = []
        for name, exchange in self._exchanges.items():
            try:
                markets = await exchange.search_markets(query, limit=limit)
                results.extend(markets)
            except Exception as e:
                logger.error(f"Search failed on {name}: {e}")
        return results

    async def place_order(
        self,
        platform: str,
        market_id: str,
        side: Side,
        price: float,
        size: float,
        **kwargs,
    ) -> dict:
        """Route an order to the correct exchange."""
        exchange = self._exchanges.get(platform)
        if not exchange:
            return {"error": f"Exchange '{platform}' not registered"}

        return await exchange.place_order(
            market_id=market_id,
            side=side,
            price=price,
            size=size,
            **kwargs,
        )

    async def cancel_all_orders(self):
        """Cancel all orders on all exchanges."""
        for name, exchange in self._exchanges.items():
            try:
                await exchange.cancel_all_orders()
            except Exception as e:
                logger.warning(f"Cancel all failed on {name}: {e}")
