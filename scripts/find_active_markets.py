#!/usr/bin/env python3
"""
Find Kalshi markets with actual trading activity and liquidity.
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

    # Get markets with high volume
    print("=" * 70)
    print("SEARCHING FOR HIGH-VOLUME ACTIVE MARKETS")
    print("=" * 70)

    resp = await client._request("GET", "/markets", params={
        "status": "open",
        "limit": 200
    })

    if resp.status_code == 200:
        data = resp.json()
        markets = data.get("markets", [])

        # Sort by volume
        markets_with_vol = [(m, m.get("volume", 0)) for m in markets]
        markets_with_vol.sort(key=lambda x: -x[1])

        print(f"\nTop 30 markets by volume:")
        for m, vol in markets_with_vol[:30]:
            if vol > 0:
                ticker = m.get("ticker", "")
                title = m.get("title", "")[:50]
                yes_ask = m.get("yes_ask", 0)
                yes_bid = m.get("yes_bid", 0)
                oi = m.get("open_interest", 0)
                close = m.get("close_time", "")[:10]
                print(f"  {ticker}")
                print(f"    {title}...")
                print(f"    Vol: {vol:,} | OI: {oi:,} | YES: {yes_bid}/{yes_ask}c | Close: {close}")
                print()

        # Also check for markets with liquidity (bid/ask spread)
        print("\n" + "=" * 70)
        print("MARKETS WITH TIGHT SPREADS (good liquidity)")
        print("=" * 70)

        liquid_markets = []
        for m in markets:
            yes_bid = m.get("yes_bid", 0) or 0
            yes_ask = m.get("yes_ask", 0) or 0
            if yes_bid > 0 and yes_ask > 0:
                spread = yes_ask - yes_bid
                if spread <= 10:  # 10 cent spread or less
                    liquid_markets.append((m, spread))

        liquid_markets.sort(key=lambda x: x[1])
        print(f"\nMarkets with spreads <= 10c: {len(liquid_markets)}")

        for m, spread in liquid_markets[:20]:
            ticker = m.get("ticker", "")
            title = m.get("title", "")[:50]
            yes_bid = m.get("yes_bid", 0)
            yes_ask = m.get("yes_ask", 0)
            vol = m.get("volume", 0)
            close = m.get("close_time", "")[:10]
            print(f"  {ticker}")
            print(f"    {title}...")
            print(f"    Spread: {spread}c | YES: {yes_bid}/{yes_ask}c | Vol: {vol:,} | Close: {close}")
            print()

    # Check specific high-profile events
    print("\n" + "=" * 70)
    print("CHECKING HIGH-PROFILE EVENT CATEGORIES")
    print("=" * 70)

    categories = [
        "PRES",  # Presidential
        "SENATE", # Senate
        "FED",   # Federal Reserve
        "ECON",  # Economy
        "WEATHER", # Weather
        "SPORT", # Sports
    ]

    for cat in categories:
        resp = await client._request("GET", "/events", params={
            "status": "open",
            "limit": 20
        })

        if resp.status_code == 200:
            events = resp.json().get("events", [])
            matching = [e for e in events if cat.lower() in e.get("event_ticker", "").lower()
                       or cat.lower() in e.get("title", "").lower()]

            if matching:
                print(f"\n{cat}: {len(matching)} events")
                for e in matching[:3]:
                    print(f"  - {e.get('event_ticker')}: {e.get('title')[:60]}")

    # Check sports / esports
    print("\n" + "=" * 70)
    print("ESPORTS & SPORTS MARKETS")
    print("=" * 70)

    resp = await client._request("GET", "/markets", params={
        "status": "open",
        "limit": 500
    })

    if resp.status_code == 200:
        markets = resp.json().get("markets", [])
        esports = [m for m in markets if "esport" in m.get("ticker", "").lower()
                   or "esport" in m.get("title", "").lower()
                   or "game" in m.get("event_ticker", "").lower()]

        print(f"E-sports related: {len(esports)}")
        for m in esports[:10]:
            ticker = m.get("ticker", "")
            title = m.get("title", "")[:50]
            vol = m.get("volume", 0)
            close = m.get("close_time", "")
            print(f"  {ticker}: {title}... | Vol: {vol} | Close: {close[:16]}")

    # Check hourly/intraday markets
    print("\n" + "=" * 70)
    print("MARKETS CLOSING SOON (next 12 hours)")
    print("=" * 70)

    now = datetime.now(timezone.utc)
    soon = now + timedelta(hours=12)

    soon_markets = []
    for m in markets:
        close_str = m.get("close_time", "")
        if close_str:
            try:
                close_time = datetime.fromisoformat(close_str.replace("Z", "+00:00"))
                if close_time < soon:
                    hours_left = (close_time - now).total_seconds() / 3600
                    soon_markets.append((m, hours_left))
            except:
                pass

    soon_markets.sort(key=lambda x: x[1])
    print(f"Markets closing in next 12h: {len(soon_markets)}")

    for m, hours in soon_markets[:20]:
        ticker = m.get("ticker", "")
        title = m.get("title", "")[:40]
        vol = m.get("volume", 0)
        yes_bid = m.get("yes_bid", 0)
        yes_ask = m.get("yes_ask", 0)
        print(f"  [{hours:.1f}h] {ticker}")
        print(f"         {title}... | YES: {yes_bid}/{yes_ask}c | Vol: {vol}")

    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
