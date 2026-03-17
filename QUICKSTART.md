# Hermes Quickstart Guide

## Step 1: Prerequisites

You need:
- Python 3.11+
- A Polymarket account with USDC deposited
- Your Polymarket wallet private key (Settings → Export Private Key)
- An Anthropic API key (for news sniping strategy)
- Optional: Google Cloud project (for Sheets + Email reporting)

## Step 2: Install

```bash
git clone <your-repo-url> hermes
cd hermes
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Step 3: Configure

```bash
cp config/.env.example .env
```

Edit `.env` with your credentials:

```env
# REQUIRED
POLY_PRIVATE_KEY=0x_your_key_from_polymarket_settings
POLY_FUNDER_ADDRESS=0x_your_wallet_address
ANTHROPIC_API_KEY=sk-ant-your_claude_api_key

# RECOMMENDED
BANKROLL=100.0
TRADING_MODE=paper   # START WITH PAPER MODE
```

### Getting your Polymarket private key:
1. Go to polymarket.com/settings
2. Click "Export Private Key" under your wallet
3. Copy the key (starts with 0x)
4. Your funder address is your wallet address shown on the same page

### Getting your Anthropic API key:
1. Go to console.anthropic.com
2. Create an API key
3. Copy it (starts with sk-ant-)

## Step 4: Paper Trade First (ALWAYS)

```bash
# Quick simulation with mock data (no API keys needed)
python paper_trader.py --budget 100 --cycles 100

# Full paper trading with real market data (needs Polymarket key)
python main.py --mode paper --budget 100
```

Watch the output. You should see:
- Market data flowing in
- Strategies scanning for opportunities
- Signals being generated and evaluated
- Paper trades being "executed" with risk controls

## Step 5: Go Live (Only After Paper Trading Validates)

```bash
# Edit .env
TRADING_MODE=live
BANKROLL=100.0

# Start with conservative settings
python main.py --mode live --budget 100 --interval 30
```

## Step 6: Set Up Reporting (Optional)

### Google Sheets:
1. Create a Google Cloud project at console.cloud.google.com
2. Enable the Google Sheets API and Gmail API
3. Create OAuth 2.0 credentials (Desktop application)
4. Download the JSON file to `config/google_credentials.json`
5. Create a blank Google Spreadsheet
6. Copy the spreadsheet ID from its URL
7. Add to `.env`:
   ```
   GOOGLE_SPREADSHEET_ID=your_spreadsheet_id
   REPORT_EMAIL_TO=your@email.com
   ```
8. First run will open a browser for OAuth authorization

## CLI Reference

```bash
# Paper trading
python main.py --mode paper --budget 200

# Live trading with specific strategies
python main.py --mode live --strategies news_sniper,logic_arb

# Change scan interval (seconds between cycles)
python main.py --mode paper --interval 15

# Available strategies:
#   news_sniper   - AI news sniping (Claude-powered)
#   epoch_sniper  - End-of-epoch crypto market sniper
#   logic_arb     - Cross-market logical arbitrage scanner
#   reality_arb   - Sports broadcast lag (needs SPORTS_API_KEY)
```

## Risk Management Defaults

| Parameter | Default | Description |
|-----------|---------|-------------|
| Max bet | 2% of bankroll | Per-trade cap |
| Daily loss limit | 10% of bankroll | Auto-pause |
| Max market exposure | 5% of bankroll | Per-market cap |
| Min confidence | 0.65 | Model threshold |
| Kelly fraction | 25% (quarter-Kelly) | Conservative sizing |
| Min bet size | $0.10 | Dust filter |

## Monitoring

Hermes logs to both console and `hermes.log`. Key log lines:
- `PAPER/LIVE [strategy] BUY $X.XX @ 0.XXX` — trade executed
- `Trade rejected: reason` — risk manager blocked a trade
- `DAILY LOSS LIMIT HIT` — trading paused for the day
- `Fetched N new headlines` — news feed activity

## Troubleshooting

**"Not authenticated — cannot place orders"**
→ Check POLY_PRIVATE_KEY and POLY_FUNDER_ADDRESS in .env

**"py-clob-client not installed"**
→ `pip install py-clob-client`

**"Anthropic client failed"**
→ Check ANTHROPIC_API_KEY in .env

**"Feed fetch failed"**
→ RSS feeds may be temporarily down — the bot retries automatically

**Rate limit errors**
→ Increase --interval (default 30s). Polymarket allows 60 orders/minute.
