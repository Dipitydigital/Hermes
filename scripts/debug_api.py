#!/usr/bin/env python3
"""Debug Kalshi API connection and data."""

import asyncio
import sys
from pathlib import Path
import json

sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import Settings
from core.kalshi_client import KalshiClient


async def main():
    settings = Settings()
    client = KalshiClient(settings)

    print(f"API Base URL: {client._base_url}")
    print(f"API Key: {settings.kalshi_api_key[:8]}...{settings.kalshi_api_key[-4:]}")
    print()

    await client.connect()

    # Check exchange status
    print("=" * 60)
    print("EXCHANGE STATUS")
    print("=" * 60)
    resp = await client._request("GET", "/exchange/status")
    print(f"Status Code: {resp.status_code}")
    if resp.status_code == 200:
        print(json.dumps(resp.json(), indent=2))

    # Check a single market in detail
    print("\n" + "=" * 60)
    print("SINGLE MARKET DETAIL (raw response)")
    print("=" * 60)

    # Get one market
    resp = await client._request("GET", "/markets", params={"limit": 1, "status": "open"})
    if resp.status_code == 200:
        markets = resp.json().get("markets", [])
        if markets:
            print(f"\nRaw market data:")
            print(json.dumps(markets[0], indent=2))

            # Get this specific market's full details
            ticker = markets[0].get("ticker")
            print(f"\n\nFetching details for: {ticker}")
            resp2 = await client._request("GET", f"/markets/{ticker}")
            if resp2.status_code == 200:
                print(json.dumps(resp2.json(), indent=2))

    # Check portfolio/trades to see recent activity
    print("\n" + "=" * 60)
    print("MY RECENT TRADES")
    print("=" * 60)
    resp = await client._request("GET", "/portfolio/fills", params={"limit": 10})
    if resp.status_code == 200:
        print(json.dumps(resp.json(), indent=2))
    else:
        print(f"Error: {resp.status_code} - {resp.text}")

    # Check open orders
    print("\n" + "=" * 60)
    print("MY OPEN ORDERS")
    print("=" * 60)
    resp = await client._request("GET", "/portfolio/orders", params={"status": "resting"})
    if resp.status_code == 200:
        print(json.dumps(resp.json(), indent=2))
    else:
        print(f"Error: {resp.status_code} - {resp.text}")

    # Try a different markets endpoint with cursor
    print("\n" + "=" * 60)
    print("MARKETS WITH VOLUME (different query)")
    print("=" * 60)

    # Try getting markets sorted differently
    resp = await client._request("GET", "/markets", params={
        "status": "open",
        "limit": 50,
    })

    if resp.status_code == 200:
        data = resp.json()
        markets = data.get("markets", [])
        cursor = data.get("cursor")
        print(f"Got {len(markets)} markets, cursor: {cursor}")

        # Print fields available
        if markets:
            print(f"\nAvailable fields: {list(markets[0].keys())}")

            # Look for any market with non-zero values
            for m in markets:
                vol = m.get("volume", 0)
                vol_24h = m.get("volume_24h", 0)
                oi = m.get("open_interest", 0)
                yes_bid = m.get("yes_bid", 0)
                yes_ask = m.get("yes_ask", 0)
                last = m.get("last_price", 0)

                if vol > 0 or vol_24h > 0 or oi > 0 or yes_bid > 0 or yes_ask > 0:
                    print(f"\nFound active market: {m.get('ticker')}")
                    print(f"  volume={vol}, volume_24h={vol_24h}, oi={oi}")
                    print(f"  yes_bid={yes_bid}, yes_ask={yes_ask}, last={last}")

    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
