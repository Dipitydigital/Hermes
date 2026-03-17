"""
Order execution engine — routes trades through risk validation,
then executes on the correct exchange (paper or live mode).

Supports multi-exchange routing: signals include a `platform` field
that determines which exchange client receives the order.
"""

import logging
import uuid
from datetime import datetime
from core.market import TradeSignal, TradeResult, Side
from core.exchange_manager import ExchangeManager
from core.risk import RiskManager
from core.db import Database

logger = logging.getLogger("hermes.executor")


class Executor:
    """
    Executes trade signals after risk validation.
    Routes orders to the correct exchange based on signal.platform.
    Supports paper trading (simulated) and live trading.
    """

    def __init__(
        self,
        exchange_manager: ExchangeManager,
        risk: RiskManager,
        db: Database,
        paper_mode: bool = True,
    ):
        self.exchanges = exchange_manager
        self.risk = risk
        self.db = db
        self.paper_mode = paper_mode
        self._trade_count = 0

    async def execute(self, signal: TradeSignal) -> TradeResult:
        """
        Full execution pipeline:
        1. Validate against risk controls
        2. Calculate position size
        3. Execute (paper or live, routed to correct exchange)
        4. Record in database
        """
        # Step 1: Risk validation
        approved, reason = await self.risk.validate_trade(signal)
        if not approved:
            logger.info(f"Trade rejected: {reason} [{signal.strategy}]")
            return TradeResult(
                signal=signal,
                executed=False,
                error=reason,
                is_paper=self.paper_mode,
            )

        # Step 2: Position sizing
        bet_size = self.risk.calculate_bet_size(signal)
        if bet_size <= 0:
            return TradeResult(
                signal=signal,
                executed=False,
                error="Kelly sizing returned 0 — edge too small or bankroll too low",
                is_paper=self.paper_mode,
            )

        signal.suggested_size = bet_size

        # Step 3: Execute
        if self.paper_mode:
            result = await self._paper_execute(signal, bet_size)
        else:
            result = await self._live_execute(signal, bet_size)

        # Step 4: Record
        if result.executed:
            await self.db.record_trade(result)
            self._trade_count += 1
            platform_tag = f"[{signal.platform}]" if signal.platform else ""
            logger.info(
                f"{'PAPER' if self.paper_mode else 'LIVE'} {platform_tag} "
                f"[{signal.strategy}] {signal.side.value} "
                f"${bet_size:.2f} @ {signal.market_price:.3f} "
                f"(conf: {signal.confidence:.2f}, edge: {signal.edge:.3f})"
            )

        return result

    async def _paper_execute(self, signal: TradeSignal, size: float) -> TradeResult:
        """Simulate a trade execution (works for any platform)."""
        return TradeResult(
            id=f"paper-{uuid.uuid4().hex[:8]}",
            signal=signal,
            executed=True,
            fill_price=signal.market_price,
            fill_size=size / signal.market_price,  # shares = USD / price
            order_id=f"paper-{self._trade_count}",
            is_paper=True,
        )

    async def _live_execute(self, signal: TradeSignal, size: float) -> TradeResult:
        """Execute a real trade, routing to the correct exchange."""
        platform = signal.platform or "polymarket"
        exchange = self.exchanges.get(platform)

        if not exchange:
            return TradeResult(
                signal=signal,
                executed=False,
                error=f"Exchange '{platform}' not available",
                is_paper=False,
            )

        try:
            response = await exchange.place_order(
                market_id=signal.token_id,
                side=signal.side,
                price=signal.market_price,
                size=size,
            )

            if "error" in response:
                return TradeResult(
                    signal=signal,
                    executed=False,
                    error=response["error"],
                    is_paper=False,
                )

            order_id = response.get("orderID", response.get("id", "unknown"))
            shares = size / signal.market_price

            return TradeResult(
                id=order_id,
                signal=signal,
                executed=True,
                fill_price=signal.market_price,
                fill_size=shares,
                order_id=order_id,
                is_paper=False,
            )

        except Exception as e:
            logger.error(f"Live execution failed on {platform}: {e}")
            return TradeResult(
                signal=signal,
                executed=False,
                error=str(e),
                is_paper=False,
            )

    @property
    def total_trades(self) -> int:
        return self._trade_count
