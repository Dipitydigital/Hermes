#!/usr/bin/env python3
"""
Run the Crypto HFT Trading Bot.

This bot trades Kalshi's 15-minute crypto markets (KXBTC15M, KXETH15M, KXSOL15M).
New markets open every 15 minutes, giving up to 96 trading opportunities per day.
"""

import asyncio
import sys
import signal as sig_module
from pathlib import Path
from datetime import datetime, timezone
import logging

sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import Settings
from core.kalshi_client import KalshiClient
from chronos.crypto_hft import CryptoHFTStrategy

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("hft_bot")

# Global flag for graceful shutdown
running = True


def signal_handler(signum, frame):
    global running
    logger.info("Shutdown signal received...")
    running = False


async def main():
    global running

    # Set up signal handlers
    sig_module.signal(sig_module.SIGINT, signal_handler)
    sig_module.signal(sig_module.SIGTERM, signal_handler)

    settings = Settings()
    client = KalshiClient(settings)

    print("=" * 70)
    print("CRYPTO HFT TRADING BOT")
    print("=" * 70)
    print(f"Trading: KXBTC15M, KXETH15M, KXSOL15M")
    print(f"Strategy: Momentum-based 15-minute binary options")
    print("=" * 70)

    # Connect to Kalshi
    logger.info("Connecting to Kalshi...")
    await client.connect()

    initial_balance = await client.get_balance()
    logger.info(f"Initial balance: ${initial_balance:.2f}")

    # Initialize strategy
    strategy = CryptoHFTStrategy(client, settings)

    # Track session stats
    session_start = datetime.now()
    trades_this_session = 0
    last_trade_time = None

    print("\nBot is running. Press Ctrl+C to stop.\n")

    try:
        while running:
            try:
                # Get current balance
                balance = await client.get_balance()

                # Run a trading cycle
                trade_signal = await strategy.run_cycle()

                if trade_signal:
                    # Check if we should trade
                    min_trade_interval = 60  # Don't trade more than once per minute
                    can_trade = (
                        last_trade_time is None or
                        (datetime.now() - last_trade_time).seconds >= min_trade_interval
                    )

                    if can_trade and balance >= 1.0:  # Minimum $1 balance
                        logger.info(f"Signal: {trade_signal.asset.name} {trade_signal.direction} "
                                  f"(edge: {trade_signal.edge:.1%})")

                        trade = await strategy.execute_trade(trade_signal, balance)
                        if trade:
                            trades_this_session += 1
                            last_trade_time = datetime.now()
                            logger.info(f"Trade #{trades_this_session} executed: "
                                      f"{trade.contracts}x {trade.direction} @ ${trade.entry_price:.2f}")
                    else:
                        if not can_trade:
                            logger.debug("Skipping trade - too soon since last trade")
                        if balance < 1.0:
                            logger.warning(f"Low balance: ${balance:.2f}")

                # Check for settled trades
                await strategy.check_settled_trades()

                # Print status every cycle
                stats = strategy.get_stats()
                new_balance = await client.get_balance()
                session_pnl = new_balance - initial_balance

                timestamp = datetime.now().strftime("%H:%M:%S")
                logger.info(
                    f"[{timestamp}] Balance: ${new_balance:.2f} | "
                    f"Session P&L: ${session_pnl:+.2f} | "
                    f"Trades: {stats['settled_trades']}/{stats['total_trades']} "
                    f"({stats['wins']}W-{stats['losses']}L)"
                )

                # Wait before next cycle
                # Check every 30 seconds to catch new markets
                await asyncio.sleep(30)

            except Exception as e:
                logger.error(f"Error in trading cycle: {e}")
                await asyncio.sleep(10)

    except asyncio.CancelledError:
        logger.info("Bot cancelled")

    finally:
        # Final stats
        print("\n" + "=" * 70)
        print("SESSION SUMMARY")
        print("=" * 70)

        final_balance = await client.get_balance()
        session_duration = datetime.now() - session_start
        stats = strategy.get_stats()

        print(f"Duration: {session_duration}")
        print(f"Initial balance: ${initial_balance:.2f}")
        print(f"Final balance: ${final_balance:.2f}")
        print(f"Session P&L: ${final_balance - initial_balance:+.2f}")
        print(f"Total trades: {stats['total_trades']}")
        print(f"Win rate: {stats['win_rate']:.1%}")
        print("=" * 70)

        await strategy.close()
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
