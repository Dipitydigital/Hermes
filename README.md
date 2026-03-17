# Hermes — Polymarket Autonomous Trading Bot

A Python-based automated trading system for Polymarket prediction markets, designed for high-frequency, low-risk, diversified betting strategies.

## Architecture

```
hermes/
├── core/                   # Foundation layer
│   ├── client.py           # Polymarket CLOB API wrapper
│   ├── wallet.py           # Wallet + auth management
│   ├── market.py           # Market data models
│   ├── orderbook.py        # WebSocket orderbook manager
│   ├── executor.py         # Order execution engine
│   ├── risk.py             # Risk management + position sizing
│   └── db.py               # SQLite persistence layer
├── strategies/             # Strategy modules (pluggable)
│   ├── base.py             # Abstract strategy interface
│   ├── news_sniper.py      # AI news sniping (Claude API)
│   ├── epoch_sniper.py     # End-of-epoch crypto sniper
│   ├── reality_arb.py      # Sports broadcast lag arbitrage
│   └── logic_arb.py        # Cross-market logical arbitrage
├── data/                   # Data ingestion
│   ├── feeds.py            # News feed aggregator (RSS, APIs)
│   ├── sports.py           # Sports data API client
│   └── oracle.py           # Chainlink oracle price feeds
├── reporting/              # Analytics + communication
│   ├── sheets.py           # Google Sheets sync
│   ├── email.py            # Daily email reports (Gmail API)
│   └── dashboard.py        # Terminal dashboard (Rich)
├── config/
│   ├── settings.py         # Central configuration
│   └── .env.example        # Environment variable template
├── tests/                  # Test suite
├── main.py                 # Entry point + orchestrator
├── paper_trader.py         # Paper trading simulator
└── requirements.txt
```

## Strategies

### 1. AI News Sniper (Priority)
Monitors news feeds + uses Claude API to assess probability impact on active markets.
Trades when model confidence exceeds market price by a configurable threshold.

### 2. Epoch Sniper
Targets 5-minute BTC/ETH/SOL up-down markets in the final 20 seconds.
Buys contracts priced 0.85-0.99 with Chainlink oracle verification.

### 3. Reality Arbitrage
Exploits broadcast delay in live sports markets using real-time data APIs.
Trades in the 15-45 second window before markets adjust.

### 4. Logical Arbitrage Scanner
Scans for mathematically impossible pricing across correlated markets.
Risk-free when found (e.g., "Trump wins" > "Republican wins").

## Setup

```bash
# Clone and install
cd hermes
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Configure
cp config/.env.example .env
# Edit .env with your keys

# Paper trade first (ALWAYS)
python paper_trader.py

# Go live (after paper trading validates)
python main.py --mode live --budget 100
```

## Risk Controls

- Max bet: 1-2% of bankroll per trade (Kelly criterion)
- Daily loss limit: 10% of bankroll (auto-pause)
- Max exposure per market: 5% of bankroll
- Minimum confidence threshold: configurable per strategy
- Paper trading mode for all strategy validation
