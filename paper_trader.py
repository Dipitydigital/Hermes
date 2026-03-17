#!/usr/bin/env python3
"""
Hermes Paper Trader — Test strategies without real money or Polymarket credentials.

This simulates the full trading pipeline using mock market data,
so you can validate your strategies before connecting a real wallet.

Usage:
    python paper_trader.py
    python paper_trader.py --budget 500 --cycles 100
"""

import argparse
import asyncio
import logging
import random
from datetime import datetime

from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from config.settings import Settings
from core.db import Database
from core.risk import RiskManager
from core.executor import Executor
from core.market import Market, TradeSignal, Side

console = Console()
logger = logging.getLogger("hermes.paper")


class MockPolymarketClient:
    """Fake client that generates simulated market data."""

    async def connect(self):
        logger.info("Mock client connected (no real API calls)")

    async def disconnect(self):
        pass

    async def get_active_markets(self, **kwargs) -> list[Market]:
        """Return simulated markets."""
        return [
            Market(
                condition_id=f"mock-btc-{i}",
                question=f"Will BTC be higher in 5 minutes? (Round {i})",
                yes_token_id=f"yes-btc-{i}",
                no_token_id=f"no-btc-{i}",
                yes_price=round(random.uniform(0.3, 0.95), 2),
                no_price=0.0,  # Will be set below
                volume=random.uniform(1000, 50000),
                liquidity=random.uniform(500, 10000),
            )
            for i in range(10)
        ]

    async def search_markets(self, query: str, **kwargs) -> list[Market]:
        return await self.get_active_markets()

    async def place_order(self, **kwargs) -> dict:
        return {"orderID": f"mock-{random.randint(1000, 9999)}"}

    async def cancel_all_orders(self):
        pass


def generate_mock_signal(
    strategy: str = "mock",
    bankroll: float = 100.0,
) -> TradeSignal:
    """Generate a realistic-looking trade signal for testing."""
    # Simulate a market where we have some edge
    market_price = round(random.uniform(0.30, 0.95), 2)
    # Our model thinks the true prob is slightly different
    edge = random.uniform(-0.15, 0.20)
    model_prob = max(0.01, min(0.99, market_price + edge))
    confidence = random.uniform(0.55, 0.95)

    side = Side.BUY if edge > 0 else Side.SELL

    return TradeSignal(
        strategy=strategy,
        market_id=f"mock-{random.randint(100, 999)}",
        token_id=f"token-{random.randint(100, 999)}",
        side=side,
        confidence=round(confidence, 3),
        model_probability=round(model_prob, 3),
        market_price=market_price,
        edge=round(edge, 3),
        reasoning=f"Mock signal: model={model_prob:.2f} vs market={market_price:.2f}",
    )


async def run_paper_test(budget: float = 100.0, cycles: int = 50):
    """Run a paper trading simulation."""
    console.print(Panel.fit(
        "[bold purple]HERMES PAPER TRADER[/bold purple]\n"
        f"Budget: ${budget:.2f}\n"
        f"Cycles: {cycles}\n"
        "Generating mock signals to test risk management + execution",
        border_style="purple",
    ))

    # Setup with mock settings
    settings = Settings(
        poly_private_key="0x" + "0" * 64,  # Dummy key
        bankroll=budget,
        trading_mode="paper",
        min_confidence=0.60,
        max_bet_pct=0.02,
        daily_loss_limit_pct=0.10,
    )

    db = Database("paper_test.db")
    await db.connect()

    risk = RiskManager(settings, db)
    mock_client = MockPolymarketClient()
    executor = Executor(mock_client, risk, db, paper_mode=True)

    await mock_client.connect()

    # Track results
    trades_executed = 0
    trades_rejected = 0
    signals_total = 0
    bankroll_history = [budget]

    for cycle in range(1, cycles + 1):
        # Generate 1-3 signals per cycle
        num_signals = random.randint(1, 3)
        signals = [
            generate_mock_signal("news_sniper" if random.random() > 0.5 else "epoch_sniper")
            for _ in range(num_signals)
        ]
        signals_total += num_signals

        for signal in signals:
            result = await executor.execute(signal)
            if result.executed:
                trades_executed += 1
                # Simulate resolution (win/loss based on model accuracy)
                # Better model confidence = higher win probability
                win_prob = signal.confidence * 0.8 + 0.1  # 50-85% win rate
                won = random.random() < win_prob

                if won:
                    pnl = result.fill_size * (1.0 - result.fill_price)
                    settings.bankroll += pnl
                else:
                    pnl = -result.cost
                    settings.bankroll += pnl

                await db.resolve_trade(
                    result.order_id.split("-")[-1] if result.order_id else "0",
                    "WIN" if won else "LOSS",
                    pnl,
                )
                risk.update_bankroll(settings.bankroll)
            else:
                trades_rejected += 1

        bankroll_history.append(settings.bankroll)

        # Print progress every 10 cycles
        if cycle % 10 == 0:
            console.print(
                f"  Cycle {cycle}/{cycles} | "
                f"Bankroll: ${settings.bankroll:.2f} | "
                f"Trades: {trades_executed} exec / {trades_rejected} rejected"
            )

    # Final report
    stats = await db.get_today_stats()
    final_bankroll = settings.bankroll
    roi = ((final_bankroll - budget) / budget) * 100

    console.print("\n")
    table = Table(title="Paper Trading Results", border_style="purple")
    table.add_column("Metric", style="bold")
    table.add_column("Value", justify="right")

    table.add_row("Starting bankroll", f"${budget:.2f}")
    table.add_row("Ending bankroll", f"${final_bankroll:.2f}")
    table.add_row("Net P&L", f"${final_bankroll - budget:+.2f}")
    table.add_row("ROI", f"{roi:+.1f}%")
    table.add_row("Total signals", str(signals_total))
    table.add_row("Trades executed", str(trades_executed))
    table.add_row("Trades rejected", str(trades_rejected))
    table.add_row("Risk rejections", f"{trades_rejected/(signals_total or 1)*100:.0f}%")

    console.print(table)

    if final_bankroll > budget:
        console.print(f"\n[green bold]Profitable session! +${final_bankroll - budget:.2f}[/green bold]")
    else:
        console.print(f"\n[red]Loss: ${budget - final_bankroll:.2f}[/red]")

    console.print(
        "\n[dim]This was a simulation with random signals. "
        "Real performance depends on strategy quality.[/dim]"
    )

    await db.close()


def main():
    parser = argparse.ArgumentParser(description="Hermes Paper Trader")
    parser.add_argument("--budget", type=float, default=100.0)
    parser.add_argument("--cycles", type=int, default=50)
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING)
    asyncio.run(run_paper_test(args.budget, args.cycles))


if __name__ == "__main__":
    main()
