#!/usr/bin/env python3
"""
Deep search for Kalshi 15-minute crypto markets and other short-term opportunities.
"""

import asyncio
import sys
from pathlib import Path
from datetime import datetime, timezone, timedelta

# Add project root to path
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

    # Get ALL events to see the full structure
    print("=" * 60)
    print("FETCHING ALL OPEN EVENTS")
    print("=" * 60)

    events = await client.get_events(limit=200, status="open")
    print(f"Total events found: {len(events)}\n")

    # Look for crypto-related events
    crypto_keywords = ["btc", "bitcoin", "eth", "ethereum", "sol", "solana", "crypto", "coin"]
    short_term_keywords = ["15", "hour", "daily", "minute", "intraday"]

    crypto_events = []
    short_term_events = []

    for event in events:
        ticker = event.get("event_ticker", "").lower()
        title = event.get("title", "").lower()

        is_crypto = any(kw in ticker or kw in title for kw in crypto_keywords)
        is_short_term = any(kw in ticker or kw in title for kw in short_term_keywords)

        if is_crypto:
            crypto_events.append(event)
        if is_short_term:
            short_term_events.append(event)

    print(f"Crypto-related events: {len(crypto_events)}")
    for e in crypto_events[:10]:
        print(f"  - {e.get('event_ticker')}: {e.get('title')}")

    print(f"\nShort-term events: {len(short_term_events)}")
    for e in short_term_events[:10]:
        print(f"  - {e.get('event_ticker')}: {e.get('title')}")

    # Now search markets directly for crypto
    print("\n" + "=" * 60)
    print("SEARCHING MARKETS FOR CRYPTO KEYWORDS")
    print("=" * 60)

    # Try to get markets with different filters
    resp = await client._request("GET", "/markets", params={"limit": 1000, "status": "open"})
    if resp.status_code == 200:
        data = resp.json()
        all_markets = data.get("markets", [])
        print(f"Total open markets: {len(all_markets)}")

        # Filter for crypto markets
        crypto_markets = []
        for m in all_markets:
            ticker = m.get("ticker", "").lower()
            title = m.get("title", "").lower()
            event_ticker = m.get("event_ticker", "").lower()

            if any(kw in ticker or kw in title or kw in event_ticker for kw in crypto_keywords):
                crypto_markets.append(m)

        print(f"Crypto markets found: {len(crypto_markets)}")
        for m in crypto_markets[:20]:
            close_time = m.get("close_time", "")
            print(f"  - {m.get('ticker')}: {m.get('title')[:60]}... | closes: {close_time}")

    # Search for markets expiring within 24 hours
    print("\n" + "=" * 60)
    print("MARKETS EXPIRING WITHIN 24 HOURS")
    print("=" * 60)

    now = datetime.now(timezone.utc)
    tomorrow = now + timedelta(hours=24)

    short_term_markets = []
    for m in all_markets:
        close_time_str = m.get("close_time", "")
        if close_time_str:
            try:
                close_time = datetime.fromisoformat(close_time_str.replace("Z", "+00:00"))
                if close_time < tomorrow:
                    hours_remaining = (close_time - now).total_seconds() / 3600
                    short_term_markets.append((m, hours_remaining))
            except:
                pass

    short_term_markets.sort(key=lambda x: x[1])
    print(f"Markets expiring within 24h: {len(short_term_markets)}")

    for m, hours in short_term_markets[:30]:
        ticker = m.get("ticker", "")
        title = m.get("title", "")[:50]
        yes_price = m.get("yes_ask", 0) / 100 if m.get("yes_ask") else 0
        volume = m.get("volume", 0)
        print(f"  [{hours:.1f}h] {ticker}: {title}... | YES: ${yes_price:.2f} | Vol: {volume}")

    # Try specific series/tickers mentioned in research
    print("\n" + "=" * 60)
    print("TRYING SPECIFIC CRYPTO SERIES TICKERS")
    print("=" * 60)

    series_to_try = [
        "KXBTC", "KXETH", "KXSOL",
        "KXBTC15M", "KXETH15M", "KXSOL15M",
        "BTC", "ETH", "SOL",
        "BITCOIN", "ETHEREUM", "CRYPTO",
        "INXBTC", "INXETH", "INXSOL",
    ]

    for series in series_to_try:
        resp = await client._request("GET", "/markets", params={
            "series_ticker": series,
            "status": "open",
            "limit": 10
        })
        if resp.status_code == 200:
            data = resp.json()
            markets = data.get("markets", [])
            if markets:
                print(f"\n{series}: Found {len(markets)} markets!")
                for m in markets[:5]:
                    print(f"  - {m.get('ticker')}: {m.get('title')[:60]}")

        # Also try as event_ticker
        resp = await client._request("GET", "/markets", params={
            "event_ticker": series,
            "status": "open",
            "limit": 10
        })
        if resp.status_code == 200:
            data = resp.json()
            markets = data.get("markets", [])
            if markets:
                print(f"\n{series} (event): Found {len(markets)} markets!")
                for m in markets[:5]:
                    print(f"  - {m.get('ticker')}: {m.get('title')[:60]}")

    # Check the series endpoint
    print("\n" + "=" * 60)
    print("CHECKING SERIES ENDPOINT")
    print("=" * 60)

    resp = await client._request("GET", "/series", params={"limit": 100})
    if resp.status_code == 200:
        data = resp.json()
        series_list = data.get("series", [])
        print(f"Total series: {len(series_list)}")

        for s in series_list:
            title = s.get("title", "").lower()
            ticker = s.get("ticker", "").lower()
            if any(kw in title or kw in ticker for kw in crypto_keywords + ["price", "range"]):
                print(f"  - {s.get('ticker')}: {s.get('title')}")
    else:
        print(f"Series endpoint returned: {resp.status_code}")

    # Look at market categories
    print("\n" + "=" * 60)
    print("MARKET CATEGORIES (unique event_ticker prefixes)")
    print("=" * 60)

    prefixes = {}
    for m in all_markets:
        event_ticker = m.get("event_ticker", "")
        if event_ticker:
            prefix = event_ticker.split("-")[0]
            if prefix not in prefixes:
                prefixes[prefix] = {"count": 0, "example": event_ticker}
            prefixes[prefix]["count"] += 1

    sorted_prefixes = sorted(prefixes.items(), key=lambda x: -x[1]["count"])
    for prefix, info in sorted_prefixes[:30]:
        print(f"  {prefix}: {info['count']} markets (e.g., {info['example']})")

    await client.disconnect()
    print("\nDone.")


if __name__ == "__main__":
    asyncio.run(main())
