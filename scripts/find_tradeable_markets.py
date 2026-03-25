#!/usr/bin/env python3
"""
Find Kalshi markets suitable for high-frequency trading with the corrected API parsing.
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

    # Get markets using the corrected client
    print("=" * 70)
    print("FETCHING ACTIVE MARKETS WITH LIQUIDITY")
    print("=" * 70)

    markets = await client.get_active_markets(limit=200)
    print(f"Parsed {len(markets)} markets")

    # Filter for markets with liquidity
    liquid_markets = [m for m in markets if m.liquidity > 0 or m.volume > 0]
    print(f"Markets with liquidity/volume: {len(liquid_markets)}")

    # Sort by liquidity
    liquid_markets.sort(key=lambda x: -x.liquidity)

    print("\nTop 20 markets by available liquidity:")
    print("-" * 70)

    now = datetime.now(timezone.utc)

    for m in liquid_markets[:20]:
        hours_left = "N/A"
        if m.end_date:
            delta = m.end_date - now
            hours_left = f"{delta.total_seconds() / 3600:.1f}h"

        print(f"\n  Ticker: {m.slug}")
        print(f"  Question: {m.question[:60]}...")
        print(f"  YES: ${m.yes_price:.2f} | NO: ${m.no_price:.2f}")
        print(f"  Liquidity: {m.liquidity:.0f} contracts | Volume: {m.volume:.0f}")
        print(f"  Expires: {hours_left} | Category: {m.category}")

    # Now check 15-minute crypto markets specifically
    print("\n\n" + "=" * 70)
    print("15-MINUTE CRYPTO MARKETS (SHORT-TERM TRADING)")
    print("=" * 70)

    crypto_series = ["KXBTC15M", "KXETH15M", "KXSOL15M", "KXDOGE15M"]

    for series in crypto_series:
        resp = await client._request("GET", "/markets", params={
            "series_ticker": series,
            "status": "open",
            "limit": 5
        })

        if resp.status_code == 200:
            raw_markets = resp.json().get("markets", [])
            if raw_markets:
                print(f"\n{series}:")
                for m in raw_markets:
                    ticker = m.get("ticker", "")
                    title = m.get("title", "")

                    # Parse prices (new format)
                    yes_ask = float(m.get("yes_ask_dollars", "0") or "0")
                    yes_bid = float(m.get("yes_bid_dollars", "0") or "0")
                    no_bid = float(m.get("no_bid_dollars", "0") or "0")
                    yes_size = float(m.get("yes_ask_size_fp", "0") or "0")
                    no_size = float(m.get("no_bid_size_fp", "0") or "0")

                    # Time remaining
                    close = m.get("expected_expiration_time") or m.get("close_time", "")
                    if close:
                        try:
                            ct = datetime.fromisoformat(close.replace("Z", "+00:00"))
                            mins = (ct - now).total_seconds() / 60
                            time_str = f"{mins:.1f} min"
                        except:
                            time_str = "?"
                    else:
                        time_str = "?"

                    print(f"  {ticker}")
                    print(f"    {title}")
                    print(f"    YES: bid=${yes_bid:.2f} ask=${yes_ask:.2f} (size: {yes_size:.0f})")
                    print(f"    NO bid: ${no_bid:.2f}")
                    print(f"    Closes in: {time_str}")

    # Check NHL games (sports) - these often have good short-term liquidity
    print("\n\n" + "=" * 70)
    print("NHL GAME MARKETS (SHORT-TERM SPORTS)")
    print("=" * 70)

    resp = await client._request("GET", "/markets", params={
        "status": "open",
        "limit": 500
    })

    if resp.status_code == 200:
        raw_markets = resp.json().get("markets", [])

        # Filter for NHL games
        nhl_markets = [m for m in raw_markets
                      if "NHL" in m.get("ticker", "").upper()
                      and "GAME" in m.get("ticker", "").upper()
                      and "MVE" not in m.get("ticker", "").upper()]  # Exclude multi-leg

        print(f"Found {len(nhl_markets)} NHL game markets")

        for m in nhl_markets[:10]:
            ticker = m.get("ticker", "")
            title = m.get("title", "")
            yes_ask = float(m.get("yes_ask_dollars", "0") or "0")
            yes_bid = float(m.get("yes_bid_dollars", "0") or "0")
            yes_size = float(m.get("yes_ask_size_fp", "0") or "0")
            volume = float(m.get("volume_fp", "0") or "0")

            close = m.get("expected_expiration_time") or m.get("close_time", "")
            if close:
                try:
                    ct = datetime.fromisoformat(close.replace("Z", "+00:00"))
                    hours = (ct - now).total_seconds() / 3600
                    time_str = f"{hours:.1f}h"
                except:
                    time_str = "?"
            else:
                time_str = "?"

            if yes_size > 0 or volume > 0:
                print(f"\n  {ticker}")
                print(f"    {title[:60]}")
                print(f"    YES: ${yes_bid:.2f}/${yes_ask:.2f} | Size: {yes_size:.0f} | Vol: {volume:.0f}")
                print(f"    Expires: {time_str}")

    # Summary
    print("\n\n" + "=" * 70)
    print("TRADEABLE MARKET SUMMARY")
    print("=" * 70)
    print(f"""
    Your balance: ${balance:.2f}

    Best options for high-frequency trading on Kalshi:

    1. 15-MINUTE CRYPTO MARKETS (KXBTC15M, KXETH15M, KXSOL15M)
       - New market every 15 minutes
       - Simple yes/no: "Will BTC price go up?"
       - Need to check liquidity (currently showing low)

    2. NHL/NBA GAME MARKETS
       - Individual game outcomes
       - Expire when game ends (hours)
       - Often have good liquidity

    3. MULTI-LEG ESPORTS (MVE) MARKETS
       - Parlay-style bets on multiple games
       - Very active but more complex

    4. DAILY CRYPTO RANGE MARKETS (KXBTC, KXETH)
       - "Will BTC be above $X at 5pm?"
       - Expire daily at market close
    """)

    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
