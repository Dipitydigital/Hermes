#!/usr/bin/env python3
"""
Monitor open positions and wait for settlement.
"""

import asyncio
import sys
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import Settings
from core.kalshi_client import KalshiClient


async def main():
    settings = Settings()
    client = KalshiClient(settings)

    print("Connecting to Kalshi...")
    await client.connect()

    # Market ticker to monitor
    ticker = "KXBTC15M-26MAR241730-30"

    print(f"\nMonitoring: {ticker}")
    print("=" * 60)

    while True:
        # Get market status
        resp = await client._request("GET", f"/markets/{ticker}")

        if resp.status_code != 200:
            print(f"Market fetch failed: {resp.status_code}")
            break

        market = resp.json().get("market", {})
        status = market.get("status", "unknown")
        result = market.get("result", "")
        yes_bid = float(market.get("yes_bid_dollars", "0"))
        yes_ask = float(market.get("yes_ask_dollars", "0"))

        close_time = market.get("expected_expiration_time", "")
        if close_time:
            try:
                ct = datetime.fromisoformat(close_time.replace("Z", "+00:00"))
                now = datetime.now(timezone.utc)
                secs = (ct - now).total_seconds()
                time_str = f"{secs:.0f}s"
            except:
                time_str = "?"
        else:
            time_str = "?"

        balance = await client.get_balance()

        timestamp = datetime.now().strftime("%H:%M:%S")
        print(f"[{timestamp}] Status: {status} | Result: {result or 'pending'} | "
              f"YES: ${yes_bid:.2f}/${yes_ask:.2f} | Balance: ${balance:.2f} | "
              f"Time: {time_str}")

        if status in ("settled", "finalized"):
            print(f"\n{'='*60}")
            print(f"MARKET SETTLED: Result = {result.upper()}")
            print(f"{'='*60}")

            # Get final balance and trades
            new_balance = await client.get_balance()
            print(f"\nFinal balance: ${new_balance:.2f}")

            # Get recent fills
            resp = await client._request("GET", "/portfolio/fills",
                                         params={"ticker": ticker, "limit": 10})
            if resp.status_code == 200:
                fills = resp.json().get("fills", [])
                print(f"\nTrades on this market:")
                for fill in fills:
                    action = fill.get("action")
                    side = fill.get("side")
                    count = float(fill.get("count_fp", "0"))
                    price = float(fill.get("yes_price_dollars", "0"))
                    fee = float(fill.get("fee_cost", "0"))
                    print(f"  {action} {count:.0f}x {side.upper()} @ ${price:.2f} (fee: ${fee})")

            break

        await asyncio.sleep(5)

    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
