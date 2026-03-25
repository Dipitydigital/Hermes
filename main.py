#!/usr/bin/env python3
"""
Hermes — Multi-Exchange Autonomous Trading Bot
Main orchestrator that runs the trading loop across Polymarket and Kalshi.

Usage:
    python main.py                     # Paper trading (default)
    python main.py --mode live         # Live trading
    python main.py --mode paper --budget 200
    python main.py --strategies news_sniper,kalshi_news_sniper,cross_platform_arb
    python main.py --exchanges polymarket,kalshi
"""

import argparse
import asyncio
import logging
import signal
import sys
from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich.live import Live
from rich.panel import Panel
from rich.text import Text

from config.settings import load_settings
from core.client import PolymarketClient
from core.kalshi_client import KalshiClient
from core.exchange_manager import ExchangeManager
from core.db import Database
from core.risk import RiskManager
from core.executor import Executor
from core.market import TradeSignal
from strategies.news_sniper import NewsSniper
from strategies.epoch_sniper import EpochSniper

console = Console()
logger = logging.getLogger("hermes")


def setup_logging(level: str = "INFO", log_file: str = "hermes.log"):
    """Configure logging to both file and console."""
    fmt = "%(asctime)s [%(name)s] %(levelname)s: %(message)s"
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format=fmt,
        handlers=[
            logging.FileHandler(log_file),
            logging.StreamHandler(),
        ],
    )


class Hermes:
    """
    Main trading bot orchestrator.

    Lifecycle:
    1. Initialize settings, exchange clients, database, risk manager
    2. Register strategies (Polymarket + Kalshi + cross-platform)
    3. Run the scan → evaluate → execute loop
    4. Log results to database + Google Sheets
    5. Send daily email reports
    """

    def __init__(self, settings):
        self.settings = settings
        self.exchange_manager = ExchangeManager()
        self.db = Database()
        self.risk = RiskManager(settings, self.db)

        # Exchange clients (registered later based on config)
        self.poly_client = None
        self.kalshi_client = None

        # Executor gets the exchange manager for multi-exchange routing
        self.executor = Executor(
            self.exchange_manager, self.risk, self.db,
            paper_mode=settings.is_paper,
        )
        self.strategies = []
        self._running = False
        self._tick_interval = 30

    def setup_exchanges(self, exchanges: list[str]):
        """Initialize and register exchange clients."""
        if "polymarket" in exchanges:
            self.poly_client = PolymarketClient(self.settings)
            self.exchange_manager.register(self.poly_client)
            logger.info("Polymarket exchange registered")

        if "kalshi" in exchanges:
            if self.settings.kalshi_enabled:
                self.kalshi_client = KalshiClient(self.settings)
                self.exchange_manager.register(self.kalshi_client)
                logger.info("Kalshi exchange registered (LIVE)")
            else:
                console.print(
                    "[yellow]Kalshi requested but KALSHI_ENABLED=false in .env — skipping[/yellow]"
                )

    def register_strategy(self, strategy_class, **kwargs):
        """Register a trading strategy, injecting the correct exchange client."""
        # Use Polymarket client as default (backward compatible)
        client = self.poly_client or self.kalshi_client
        if not client:
            logger.warning(f"No exchange client available for {strategy_class}")
            return

        strategy = strategy_class(client, self.settings, **kwargs)

        # Inject Kalshi client for Kalshi-specific strategies
        if hasattr(strategy, "set_kalshi_client") and self.kalshi_client:
            strategy.set_kalshi_client(self.kalshi_client)

        # Inject Polymarket client for cross-platform strategies
        if hasattr(strategy, "set_poly_client") and self.poly_client:
            strategy.set_poly_client(self.poly_client)

        self.strategies.append(strategy)
        logger.info(f"Registered strategy: {strategy.name}")

    async def start(self):
        """Start the trading bot."""
        # Build exchange list for display
        exchange_names = list(self.exchange_manager.exchanges.keys())
        strategy_names = ", ".join(s.name for s in self.strategies)

        console.print(Panel.fit(
            "[bold purple]HERMES[/bold purple] — Multi-Exchange Trading Bot\n"
            f"Mode: [bold]{'PAPER' if self.settings.is_paper else 'LIVE'}[/bold]\n"
            f"Exchanges: [bold]{', '.join(exchange_names)}[/bold]\n"
            f"Bankroll: [bold]${self.settings.bankroll:.2f}[/bold]\n"
            f"Strategies: {strategy_names}\n"
            f"Max bet: ${self.settings.max_bet_size:.2f} "
            f"({self.settings.max_bet_pct*100:.0f}% of bankroll)",
            title="Starting Up",
            border_style="purple",
        ))

        # Initialize database
        await self.db.connect()
        await self.db.log_bankroll(self.settings.bankroll, reason="Session start")

        # Connect to all exchanges
        results = await self.exchange_manager.connect_all()
        for name, success in results.items():
            if success:
                console.print(f"  [green]{name}[/green] connected")
            else:
                console.print(f"  [yellow]{name}[/yellow] failed — running in data-only mode")

        self._running = True
        logger.info("Hermes started — entering main loop")

        try:
            await self._main_loop()
        except KeyboardInterrupt:
            console.print("\n[yellow]Shutting down gracefully...[/yellow]")
        finally:
            await self.shutdown()

    async def _main_loop(self):
        """
        Core trading loop:
        1. Each strategy scans for opportunities
        2. Signals are validated and sized by risk manager
        3. Approved signals are executed (routed to correct exchange)
        4. Results are logged
        """
        cycle = 0

        while self._running:
            cycle += 1
            cycle_start = datetime.utcnow()

            try:
                all_signals: list[TradeSignal] = []

                # Scan all active strategies
                for strategy in self.strategies:
                    if not strategy.is_active:
                        continue
                    try:
                        signals = await strategy.scan()
                        all_signals.extend(signals)
                    except Exception as e:
                        logger.error(f"Strategy {strategy.name} scan failed: {e}")

                # Sort by edge * confidence (best opportunities first)
                all_signals.sort(
                    key=lambda s: abs(s.edge) * s.confidence,
                    reverse=True,
                )

                # Execute top signals (max 5 per cycle to manage rate limits)
                executed = 0
                for signal in all_signals[:5]:
                    result = await self.executor.execute(signal)
                    if result.executed:
                        executed += 1

                # Status update
                if cycle % 10 == 0 or executed > 0:
                    stats = await self.db.get_today_stats()
                    self._print_status(cycle, stats, len(all_signals), executed)

            except Exception as e:
                logger.error(f"Main loop error (cycle {cycle}): {e}")

            # Wait for next tick
            elapsed = (datetime.utcnow() - cycle_start).total_seconds()
            sleep_time = max(1, self._tick_interval - elapsed)
            await asyncio.sleep(sleep_time)

    def _print_status(self, cycle: int, stats: dict, signals: int, executed: int):
        """Print a status line to console."""
        mode = "PAPER" if self.settings.is_paper else "LIVE"
        exchanges = "/".join(self.exchange_manager.exchanges.keys())
        pnl = stats.get("net_pnl", 0)
        pnl_color = "green" if pnl >= 0 else "red"
        win_rate = stats.get("win_rate", 0)

        console.print(
            f"[dim]Cycle {cycle}[/dim] | "
            f"[bold]{mode}[/bold] [{exchanges}] | "
            f"Signals: {signals} | "
            f"Executed: {executed} | "
            f"Today: {stats.get('total_trades', 0)} trades | "
            f"W/L: {stats.get('wins', 0)}/{stats.get('losses', 0)} | "
            f"WR: {win_rate:.0f}% | "
            f"PnL: [{pnl_color}]${pnl:+.2f}[/{pnl_color}] | "
            f"Bank: ${self.settings.bankroll:.2f}"
        )

    async def shutdown(self):
        """Clean up all resources."""
        self._running = False

        # Cleanup strategies
        for strategy in self.strategies:
            if hasattr(strategy, "cleanup"):
                await strategy.cleanup()

        # Cancel open orders on all exchanges (live mode only)
        if not self.settings.is_paper:
            await self.exchange_manager.cancel_all_orders()

        # Final bankroll log
        await self.db.log_bankroll(self.settings.bankroll, reason="Session end")

        # Disconnect all exchanges
        await self.exchange_manager.disconnect_all()
        await self.db.close()

        # Print final stats
        console.print("\n[bold]Session Summary[/bold]")
        console.print(f"Total trades executed: {self.executor.total_trades}")
        for s in self.strategies:
            console.print(f"  {s.name}: {s.signals_generated} signals generated")
        console.print("[green]Hermes shut down cleanly.[/green]")


def parse_args():
    parser = argparse.ArgumentParser(description="Hermes Multi-Exchange Trading Bot")
    parser.add_argument(
        "--mode", choices=["paper", "live"], default="paper",
        help="Trading mode (default: paper)"
    )
    parser.add_argument(
        "--budget", type=float, default=None,
        help="Starting bankroll in USD (overrides .env)"
    )
    parser.add_argument(
        "--strategies", type=str, default="news_sniper,epoch_sniper,logic_arb",
        help="Comma-separated list of strategies to run"
    )
    parser.add_argument(
        "--exchanges", type=str, default="polymarket",
        help="Comma-separated exchanges: polymarket,kalshi (default: polymarket)"
    )
    parser.add_argument(
        "--interval", type=int, default=30,
        help="Seconds between scan cycles (default: 30)"
    )
    parser.add_argument(
        "--chronos", action="store_true",
        help="Enable Chronos timezone arbitrage strategy"
    )
    parser.add_argument(
        "--dashboard", action="store_true",
        help="Start the Chronos dashboard server"
    )
    return parser.parse_args()


async def main():
    args = parse_args()
    settings = load_settings()

    # Override from CLI args
    settings.trading_mode = args.mode
    if args.budget:
        settings.bankroll = args.budget

    setup_logging(settings.log_level, settings.log_file)

    # Build the bot
    hermes = Hermes(settings)
    hermes._tick_interval = args.interval

    # Setup exchanges
    exchanges = [e.strip() for e in args.exchanges.split(",")]
    hermes.setup_exchanges(exchanges)

    # Register strategies
    from strategies.logic_arb import LogicArbScanner
    from strategies.reality_arb import RealityArbitrage
    from strategies.kalshi_news_sniper import KalshiNewsSniper
    from strategies.kalshi_logic_arb import KalshiLogicArbScanner
    from strategies.cross_platform_arb import CrossPlatformArb

    strategy_map = {
        # Polymarket strategies
        "news_sniper": NewsSniper,
        "epoch_sniper": EpochSniper,
        "logic_arb": LogicArbScanner,
        "reality_arb": RealityArbitrage,
        # Kalshi strategies
        "kalshi_news_sniper": KalshiNewsSniper,
        "kalshi_logic_arb": KalshiLogicArbScanner,
        # Cross-platform
        "cross_platform_arb": CrossPlatformArb,
    }

    # Add Chronos strategy if enabled
    if args.chronos or settings.chronos_enabled:
        from chronos.strategy import ChronosStrategy
        strategy_map["chronos"] = ChronosStrategy
        console.print("[cyan]Chronos timezone arbitrage enabled[/cyan]")

        # Start dashboard if requested
        if args.dashboard or settings.dashboard_enabled:
            import threading
            import uvicorn

            def run_dashboard():
                from dashboard.api.main import app
                uvicorn.run(
                    app,
                    host="0.0.0.0",
                    port=settings.dashboard_port,
                    log_level="warning",
                )

            dashboard_thread = threading.Thread(target=run_dashboard, daemon=True)
            dashboard_thread.start()
            console.print(f"[cyan]Dashboard running at http://localhost:{settings.dashboard_port}[/cyan]")

    for name in args.strategies.split(","):
        name = name.strip()
        if name in strategy_map:
            hermes.register_strategy(strategy_map[name])
        else:
            console.print(f"[yellow]Unknown strategy: {name}[/yellow]")

    # Register Chronos if enabled via flag
    if args.chronos and "chronos" not in args.strategies:
        hermes.register_strategy(strategy_map["chronos"])

    if not hermes.strategies:
        console.print("[red]No strategies registered — exiting[/red]")
        return

    # Handle SIGINT/SIGTERM
    loop = asyncio.get_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, lambda: asyncio.create_task(hermes.shutdown()))

    await hermes.start()


if __name__ == "__main__":
    asyncio.run(main())
