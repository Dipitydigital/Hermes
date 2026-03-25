#!/usr/bin/env python3
"""
Deep dive into Kalshi's 15-minute crypto markets for HFT trading.
"""

import asyncio
import sys
from pathlib import Path
from datetime import datetime, timezone, timedelta

sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import Settings
from core.kalshi_client import KalshiClient


async def main():
    settings = Settings()
    client = KalshiClient(settings)

    print("Connecting to Kalshi...")
    await client.connect()

    balance = await client.get_balance()
    print(f"Current balance: ${balance:.2f}\n")

    # Get 15-minute markets
    series_15min = ["KXBTC15M", "KXETH15M", "KXSOL15M", "KXDOGE15M", "KXBCH15M"]

    print("=" * 70)
    print("15-MINUTE CRYPTO MARKETS - DETAILED VIEW")
    print("=" * 70)

    for series in series_15min:
        print(f"\n{'='*60}")
        print(f"SERIES: {series}")
        print("=" * 60)

        resp = await client._request("GET", "/markets", params={
            "series_ticker": series,
            "status": "open",
            "limit": 50
        })

        if resp.status_code == 200:
            data = resp.json()
            markets = data.get("markets", [])
            print(f"Open markets: {len(markets)}")

            for m in markets[:10]:
                ticker = m.get("ticker", "")
                title = m.get("title", "")
                close_time = m.get("close_time", "")
                yes_ask = m.get("yes_ask", 0)
                yes_bid = m.get("yes_bid", 0)
                no_ask = m.get("no_ask", 0)
                no_bid = m.get("no_bid", 0)
                volume = m.get("volume", 0)
                open_interest = m.get("open_interest", 0)
                last_price = m.get("last_price", 0)

                # Calculate time until close
                if close_time:
                    try:
                        ct = datetime.fromisoformat(close_time.replace("Z", "+00:00"))
                        now = datetime.now(timezone.utc)
                        remaining = ct - now
                        mins = remaining.total_seconds() / 60
                    except:
                        mins = "?"
                else:
                    mins = "?"

                print(f"\n  Ticker: {ticker}")
                print(f"  Title: {title}")
                print(f"  Closes in: {mins:.1f} min" if isinstance(mins, float) else f"  Closes in: {mins}")
                print(f"  YES: bid={yes_bid}c ask={yes_ask}c | NO: bid={no_bid}c ask={no_ask}c")
                print(f"  Last: {last_price}c | Volume: {volume} | OI: {open_interest}")

            # Also check closed/settled markets to understand the pattern
            resp2 = await client._request("GET", "/markets", params={
                "series_ticker": series,
                "status": "settled",
                "limit": 10
            })
            if resp2.status_code == 200:
                settled = resp2.json().get("markets", [])
                if settled:
                    print(f"\n  Recent Settled Markets: {len(settled)}")
                    for m in settled[:5]:
                        ticker = m.get("ticker", "")
                        result = m.get("result", "")
                        print(f"    - {ticker}: result={result}")

    # Also check daily crypto markets
    print("\n\n" + "=" * 70)
    print("DAILY CRYPTO MARKETS (KXBTC, KXETH) - FOR COMPARISON")
    print("=" * 70)

    for series in ["KXBTC", "KXETH", "KXSOL"]:
        print(f"\n--- {series} ---")
        resp = await client._request("GET", "/markets", params={
            "series_ticker": series,
            "status": "open",
            "limit": 20
        })

        if resp.status_code == 200:
            data = resp.json()
            markets = data.get("markets", [])
            print(f"Open markets: {len(markets)}")

            # Group by close time
            by_close = {}
            for m in markets:
                close_time = m.get("close_time", "")
                if close_time:
                    key = close_time[:13]  # Group by date+hour
                    if key not in by_close:
                        by_close[key] = []
                    by_close[key].append(m)

            for close_key, market_group in sorted(by_close.items())[:3]:
                print(f"\n  Closing at {close_key}: {len(market_group)} markets")
                for m in market_group[:3]:
                    ticker = m.get("ticker", "")
                    title = m.get("title", "")[:40]
                    yes_ask = m.get("yes_ask", 0)
                    volume = m.get("volume", 0)
                    print(f"    {ticker}: {title}... | YES: {yes_ask}c | Vol: {volume}")

    # Test orderbook depth on a 15-min market
    print("\n\n" + "=" * 70)
    print("ORDERBOOK ANALYSIS - 15 MIN MARKET")
    print("=" * 70)

    resp = await client._request("GET", "/markets", params={
        "series_ticker": "KXBTC15M",
        "status": "open",
        "limit": 1
    })

    if resp.status_code == 200 and resp.json().get("markets"):
        market = resp.json()["markets"][0]
        ticker = market.get("ticker")
        print(f"\nAnalyzing orderbook for: {ticker}")

        ob = await client.get_orderbook(ticker)
        print(f"\nBids (YES):")
        for lvl in ob.bids[:5]:
            print(f"  ${lvl.price:.2f} x {lvl.size:.0f}")

        print(f"\nAsks (NO):")
        for lvl in ob.asks[:5]:
            print(f"  ${lvl.price:.2f} x {lvl.size:.0f}")

    await client.disconnect()
    print("\nDone.")


if __name__ == "__main__":
    asyncio.run(main())
