#!/usr/bin/env python3
"""
Quick trade on 15-minute crypto market.
"""

import asyncio
import sys
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import Settings
from core.kalshi_client import KalshiClient
from core.market import Side


async def main():
    settings = Settings()
    client = KalshiClient(settings)

    print("Connecting to Kalshi...")
    await client.connect()

    balance = await client.get_balance()
    print(f"Current balance: ${balance:.2f}")

    # Get current BTC 15-min market
    resp = await client._request("GET", "/markets", params={
        "series_ticker": "KXBTC15M",
        "status": "open",
        "limit": 1
    })

    if resp.status_code != 200:
        print(f"Failed to get markets: {resp.status_code}")
        return

    markets = resp.json().get("markets", [])
    if not markets:
        print("No open BTC 15-min markets found")
        return

    market = markets[0]
    ticker = market.get("ticker")
    title = market.get("title")
    yes_ask = float(market.get("yes_ask_dollars", "0.50"))
    yes_bid = float(market.get("yes_bid_dollars", "0.50"))
    yes_size = float(market.get("yes_ask_size_fp", "0"))
    no_bid = float(market.get("no_bid_dollars", "0.50"))

    close_time = market.get("expected_expiration_time", "")
    if close_time:
        ct = datetime.fromisoformat(close_time.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        mins_left = (ct - now).total_seconds() / 60
    else:
        mins_left = "?"

    print(f"\nMarket: {ticker}")
    print(f"Title: {title}")
    print(f"Time remaining: {mins_left:.1f} minutes")
    print(f"YES: bid=${yes_bid:.2f} / ask=${yes_ask:.2f} (size: {yes_size:.0f})")
    print(f"NO bid: ${no_bid:.2f}")

    # Calculate position size
    # Risk 20% of bankroll on this test trade
    risk_amount = balance * 0.20
    contracts = int(risk_amount / yes_ask)
    contracts = max(1, min(contracts, int(yes_size)))  # At least 1, at most available

    print(f"\nPlanning to buy {contracts} YES contracts at ${yes_ask:.2f}")
    print(f"Total cost: ${contracts * yes_ask:.2f}")
    print(f"Potential profit if YES: ${contracts * (1.0 - yes_ask):.2f}")
    print(f"Potential loss if NO: ${contracts * yes_ask:.2f}")

    # Check if the market is about to close (need at least 2 mins)
    if isinstance(mins_left, float) and mins_left < 2:
        print("\nMarket closing too soon, skipping trade")
        await client.disconnect()
        return

    # Place the trade
    print(f"\nPlacing order...")

    result = await client.place_order(
        market_id=f"{ticker}:yes",
        side=Side.BUY,
        price=yes_ask,
        size=contracts * yes_ask,  # USD amount
    )

    if "error" in result:
        print(f"Order failed: {result['error']}")
    else:
        print(f"Order placed! ID: {result.get('orderID')}")
        print(f"Details: {result.get('order', {})}")

    # Check new balance
    await asyncio.sleep(1)
    new_balance = await client.get_balance()
    print(f"\nNew balance: ${new_balance:.2f}")
    print(f"Change: ${new_balance - balance:.2f}")

    # Check positions
    positions = await client.get_positions()
    print(f"\nOpen positions: {len(positions)}")
    for p in positions:
        print(f"  {p['market_id']}: {p['side']} {p['size']} @ ${p['avg_entry_price']:.2f}")

    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
