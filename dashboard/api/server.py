#!/usr/bin/env python3
"""
Trading Dashboard API Server
FastAPI backend with WebSocket for real-time trading updates.
Based on SafeCompounder strategy from reference repo.
"""

import asyncio
import json
import sys
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from dataclasses import dataclass
import logging

# Add parent path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
import uvicorn

from config.settings import Settings
from core.kalshi_client import KalshiClient
from core.market import Side

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("dashboard")

# =============================================================================
# DATA MODELS
# =============================================================================

@dataclass
class TradingState:
    running: bool = False
    balance: float = 0.0
    initial_balance: float = 0.0
    pnl: float = 0.0
    wins: int = 0
    losses: int = 0
    open_positions: int = 0
    total_trades: int = 0
    markets_scanned: int = 0
    opportunities_found: int = 0
    equity_history: List[Dict] = None
    recent_trades: List[Dict] = None

    def __post_init__(self):
        if self.equity_history is None:
            self.equity_history = []
        if self.recent_trades is None:
            self.recent_trades = []

    @property
    def win_rate(self) -> float:
        total = self.wins + self.losses
        return self.wins / total if total > 0 else 0.0

    def to_dict(self) -> dict:
        return {
            "running": self.running,
            "balance": self.balance,
            "initial_balance": self.initial_balance,
            "pnl": self.pnl,
            "wins": self.wins,
            "losses": self.losses,
            "win_rate": self.win_rate,
            "open_positions": self.open_positions,
            "total_trades": self.total_trades,
            "markets_scanned": self.markets_scanned,
            "opportunities_found": self.opportunities_found,
            "equity_history": self.equity_history[-100:],
            "recent_trades": self.recent_trades[-50:],
        }


# =============================================================================
# SAFE COMPOUNDER STRATEGY - From Reference Repo
# =============================================================================

# Skip sports/entertainment — too unpredictable
# REDUCED list - removed overly broad prefixes like KXMV
SKIP_PREFIXES = [
    # Sports leagues
    "KXNBA", "KXNFL", "KXNHL", "KXMLB", "KXUFC", "KXPGA", "KXATP",
    "KXEPL", "KXUCL", "KXLIGA", "KXSERIE", "KXBUNDES", "KXLIGUE",
    "KXMMA", "KXBOXING", "KXGOLF", "KXTENNIS", "KXWRESTLING", "KXFORMULA",
    "KXNCAAB", "KXNCAAF", "KXNCAAM",
    # Entertainment
    "KXOSCAR", "KXBAFTA", "KXSAG", "KXSNL", "KXSURVIVOR", "KXTRAITORS",
    # Mentions - unpredictable
    "KXMENTION", "KXTMENTION", "KXTRUMPMENTION", "KXTRUMPSAY",
    "KXSPEECH", "KXTSPEECH", "KXADDRESS",
]

SKIP_TITLE_PHRASES = ["mention", "say in", "speech mention", "address mention"]

# Thresholds (dollars 0.00-1.00) - VERY LOOSE for small balance
MIN_VOLUME = 0              # No volume requirement
MIN_PRICE = 0.50            # Minimum price to consider (50¢)
MIN_EDGE = 0.01             # Edge must be > $0.01 (1 cent!)
MAX_POSITION_PCT = 0.30     # Max 30% of portfolio per position
KELLY_FRACTION = 0.50       # Half-Kelly
MAX_POSITIONS = 10          # Max concurrent positions


def should_skip(ticker: str) -> bool:
    """Check if market should be skipped based on category."""
    upper = ticker.upper()
    return any(upper.startswith(p.upper()) for p in SKIP_PREFIXES)


def estimate_true_no_prob(yes_last: float, hours_to_expiry: float) -> float:
    """
    Estimate true probability that NO wins.
    Based on SafeCompounder logic from reference repo.
    """
    base_prob = 1.0 - yes_last

    if hours_to_expiry <= 0:
        return base_prob

    if hours_to_expiry <= 24:
        if yes_last <= 0.05:
            return min(0.99, base_prob + 0.04)
        elif yes_last <= 0.10:
            return min(0.98, base_prob + 0.03)
        elif yes_last <= 0.15:
            return min(0.97, base_prob + 0.02)
        else:
            return min(0.96, base_prob + 0.01)
    elif hours_to_expiry <= 72:
        if yes_last <= 0.05:
            return min(0.99, base_prob + 0.03)
        elif yes_last <= 0.10:
            return min(0.97, base_prob + 0.02)
        else:
            return base_prob + 0.01
    elif hours_to_expiry <= 168:
        if yes_last <= 0.05:
            return min(0.98, base_prob + 0.02)
        elif yes_last <= 0.10:
            return min(0.96, base_prob + 0.01)
        else:
            return base_prob
    else:
        if yes_last <= 0.03:
            return min(0.97, base_prob + 0.01)
        return base_prob


def kelly_fraction_calc(prob_win: float, payout_ratio: float) -> float:
    """Kelly fraction for a binary bet."""
    if payout_ratio <= 0 or prob_win <= 0:
        return 0.0
    prob_lose = 1.0 - prob_win
    f = (prob_win * payout_ratio - prob_lose) / payout_ratio
    return max(0.0, f)


# =============================================================================
# TRADING ENGINE
# =============================================================================

class TradingEngine:
    """SafeCompounder-based trading engine."""

    def __init__(self):
        self.client: Optional[KalshiClient] = None
        self.state = TradingState()
        self.positions: Dict[str, dict] = {}
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()
        self.websockets: List[WebSocket] = []
        self.trade_counter = 0

    async def connect(self):
        """Connect to Kalshi."""
        if self.client is None:
            settings = Settings()
            self.client = KalshiClient(settings)
            await self.client.connect()
            self.state.balance = await self.client.get_balance()
            self.state.initial_balance = self.state.balance
            logger.info(f"Connected to Kalshi | Balance: ${self.state.balance:.2f}")

    async def start(self):
        """Start the trading engine."""
        if self.state.running:
            return
        await self.connect()
        self._stop_event.clear()
        self.state.running = True
        self._task = asyncio.create_task(self._trading_loop())
        logger.info("Trading engine started - SafeCompounder mode")
        await self._broadcast_state()

    async def stop(self):
        """Stop the trading engine."""
        if not self.state.running:
            return
        self._stop_event.set()
        self.state.running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("Trading engine stopped")
        await self._broadcast_state()

    async def _trading_loop(self):
        """Main trading loop - runs SafeCompounder scan."""
        cycle = 0
        while not self._stop_event.is_set():
            try:
                cycle += 1
                logger.info(f"=== Trading Cycle {cycle} ===")

                # Check settlements first
                await self._check_settlements()

                # Only scan if we have room for more positions
                if len(self.positions) < MAX_POSITIONS:
                    await self._run_safe_compounder()

                # Update balance
                self.state.balance = await self.client.get_balance()
                self.state.pnl = self.state.balance - self.state.initial_balance
                self.state.open_positions = len(self.positions)

                # Add to equity history
                self.state.equity_history.append({
                    "time": datetime.now(timezone.utc).isoformat(),
                    "value": self.state.balance,
                    "pnl": self.state.pnl,
                })

                await self._broadcast_state()

                # Wait between cycles (30 seconds)
                await asyncio.sleep(30)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Trading loop error: {e}")
                await asyncio.sleep(30)

    async def _run_safe_compounder(self):
        """Run SafeCompounder strategy - scan ALL markets for NO-side edge."""
        try:
            # Step 1: Fetch all markets
            logger.info("Fetching all active markets...")
            markets = await self._fetch_all_markets()
            self.state.markets_scanned = len(markets)
            logger.info(f"Fetched {len(markets)} markets")

            # Step 2: Find NO candidates (YES last <= 40%)
            candidates = self._find_no_candidates(markets)
            logger.info(f"Found {len(candidates)} NO-side candidates (YES <= 40%)")

            if not candidates:
                # Debug: show some sample markets
                for m in markets[:5]:
                    ticker = m.get("ticker", "?")
                    yes_price = self._get_yes_price(m)
                    logger.info(f"  Sample: {ticker} YES={yes_price}")

            # Step 3: Check orderbook and calculate edge
            opportunities = await self._check_orderbooks(candidates)
            self.state.opportunities_found = len(opportunities)
            logger.info(f"Found {len(opportunities)} opportunities with edge >= ${MIN_EDGE:.2f}")

            # Step 4: Place orders on best opportunities
            if opportunities:
                # Sort by edge descending
                sorted_opps = sorted(opportunities, key=lambda x: -x["edge"])
                await self._place_orders(sorted_opps[:5])  # Top 5
            else:
                logger.info("No opportunities found this cycle - waiting for edge...")

        except Exception as e:
            logger.error(f"SafeCompounder error: {e}")
            import traceback
            traceback.print_exc()

    async def _fetch_all_markets(self) -> List[Dict]:
        """Fetch all active markets from Kalshi with pagination."""
        all_markets = []
        cursor = None
        page = 0

        while True:
            try:
                params = {"status": "open", "limit": 200}
                if cursor:
                    params["cursor"] = cursor

                resp = await self.client._request("GET", "/markets", params=params)
                if resp.status_code != 200:
                    break

                data = resp.json()
                markets = data.get("markets", [])
                all_markets.extend(markets)

                cursor = data.get("cursor")
                if not cursor or not markets:
                    break

                page += 1
                if page > 30:  # Safety cap
                    break

                await asyncio.sleep(0.15)

            except Exception as e:
                logger.error(f"Error fetching markets page {page}: {e}")
                break

        return all_markets

    def _find_no_candidates(self, markets: List[Dict]) -> List[Dict]:
        """Filter markets to NO-side candidates."""
        candidates = []
        now = datetime.now(timezone.utc)

        skipped_category = 0
        skipped_volume = 0
        skipped_price = 0
        skipped_time = 0

        for m in markets:
            ticker = m.get("ticker", "")

            # Skip unwanted categories
            if should_skip(ticker):
                skipped_category += 1
                continue

            title_lower = m.get("title", "").lower()
            if any(phrase in title_lower for phrase in SKIP_TITLE_PHRASES):
                skipped_category += 1
                continue

            # Volume check
            volume = int(float(m.get("volume", 0) or 0))
            if volume < MIN_VOLUME:
                skipped_volume += 1
                continue

            # Get YES last price (dollar format)
            yes_last = self._get_yes_price(m)
            if yes_last is None or yes_last > 0.40:  # Only consider YES <= 40%
                skipped_price += 1
                continue

            # Time to expiry
            close_time = m.get("close_time") or m.get("expected_expiration_time", "")
            if not close_time:
                skipped_time += 1
                continue

            try:
                expiry = datetime.fromisoformat(close_time.replace("Z", "+00:00"))
                hours_to_expiry = max(0, (expiry - now).total_seconds() / 3600)
            except:
                skipped_time += 1
                continue

            if hours_to_expiry <= 0:
                skipped_time += 1
                continue

            # Calculate true NO probability
            true_no_prob = estimate_true_no_prob(yes_last, hours_to_expiry)

            candidates.append({
                **m,
                "_yes_last": yes_last,
                "_true_no_prob": true_no_prob,
                "_hours_to_expiry": round(hours_to_expiry, 1),
                "_days_to_expiry": round(hours_to_expiry / 24, 1),
            })

        logger.info(f"Filter stats: {skipped_category} skipped (category), {skipped_volume} (volume), {skipped_price} (price>40%), {skipped_time} (time)")
        return candidates

    def _get_yes_price(self, market: Dict) -> Optional[float]:
        """Get YES price in dollar format (0.00-1.00)."""
        # Try different field names
        for field in ["last_price_dollars", "yes_ask_dollars", "last_price", "yes_ask"]:
            val = market.get(field)
            if val:
                try:
                    price = float(val)
                    # Convert cents to dollars if > 1
                    if price > 1.0:
                        price = price / 100.0
                    return price
                except:
                    pass
        return None

    async def _check_orderbooks(self, candidates: List[Dict]) -> List[Dict]:
        """Check orderbooks and find trades with sufficient edge."""
        opportunities = []

        for i, m in enumerate(candidates[:100]):  # Limit to 100 to avoid rate limits
            ticker = m["ticker"]
            true_no_prob = m["_true_no_prob"]
            yes_last = m["_yes_last"]

            # Skip if we already have a position
            if ticker in self.positions:
                continue

            try:
                # Get orderbook
                resp = await self.client._request(
                    "GET", f"/markets/{ticker}/orderbook", params={"depth": 5}
                )
                if resp.status_code != 200:
                    continue

                ob = resp.json().get("orderbook", {})
                await asyncio.sleep(0.12)

                # Find lowest NO ask (from YES bids)
                yes_bids = ob.get("yes", [])
                no_bids = ob.get("no", [])

                lowest_no_ask = None
                if yes_bids:
                    try:
                        # Highest YES bid = lowest NO ask equivalent
                        prices = [float(b[0]) for b in yes_bids]
                        highest_yes_bid = max(prices)
                        # Convert cents to dollars if needed
                        if highest_yes_bid > 1.0:
                            highest_yes_bid = highest_yes_bid / 100.0
                        lowest_no_ask = 1.0 - highest_yes_bid
                    except:
                        pass

                # Also check NO side directly
                if no_bids and lowest_no_ask is None:
                    try:
                        prices = [float(b[0]) for b in no_bids]
                        best_no_bid = max(prices)
                        if best_no_bid > 1.0:
                            best_no_bid = best_no_bid / 100.0
                        lowest_no_ask = best_no_bid + 0.02
                    except:
                        pass

                if lowest_no_ask is None:
                    continue

                if lowest_no_ask < MIN_NO_ASK:
                    continue

                # Calculate edge
                edge = true_no_prob - lowest_no_ask
                if edge < MIN_EDGE:
                    continue

                # Our price = lowest_no_ask - 1 cent (maker order)
                our_price = lowest_no_ask - 0.01
                if our_price < MIN_NO_ASK:
                    continue

                # Calculate ROI
                profit_per_contract = 1.0 - our_price
                roi_pct = profit_per_contract / our_price * 100
                days = max(m["_days_to_expiry"], 0.1)
                annualized_roi = (profit_per_contract / our_price) * (365 / days) * 100

                opportunities.append({
                    "ticker": ticker,
                    "title": m.get("title", "")[:60],
                    "side": "no",
                    "yes_last": yes_last,
                    "true_no_prob": true_no_prob,
                    "lowest_no_ask": lowest_no_ask,
                    "our_price": our_price,
                    "edge": edge,
                    "profit": profit_per_contract,
                    "roi_pct": roi_pct,
                    "annualized_roi": annualized_roi,
                    "volume": int(float(m.get("volume", 0) or 0)),
                    "days_to_expiry": m["_days_to_expiry"],
                })

                # Log good opportunities
                logger.info(
                    f"OPPORTUNITY: {ticker[:30]} | NO@{our_price*100:.0f}¢ | "
                    f"edge:{edge*100:.1f}¢ | YES@{yes_last*100:.0f}¢ | "
                    f"{roi_pct:.1f}% ROI | {m['_days_to_expiry']:.1f}d"
                )

            except Exception as e:
                logger.debug(f"Orderbook error {ticker}: {e}")
                continue

            if (i + 1) % 20 == 0:
                logger.info(f"Checked {i+1}/{len(candidates[:100])} orderbooks, {len(opportunities)} viable")

        return opportunities

    async def _place_orders(self, opportunities: List[Dict]):
        """Place NO-side maker orders."""
        balance = self.state.balance
        if balance < 1.0:
            return

        for opp in opportunities:
            ticker = opp["ticker"]

            # Skip if already positioned
            if ticker in self.positions:
                continue

            # Already have enough positions?
            if len(self.positions) >= MAX_POSITIONS:
                break

            # Position sizing
            max_position = balance * MAX_POSITION_PCT
            price = opp["our_price"]
            payout_ratio = (1.0 - price) / price
            kf = kelly_fraction_calc(opp["true_no_prob"], payout_ratio)
            half_kelly = kf * KELLY_FRACTION
            kelly_position = balance * half_kelly

            position_value = min(kelly_position, max_position)
            contracts = max(1, int(position_value / price))
            contracts = min(contracts, 25)  # Cap at 25 contracts

            try:
                # Place order - using the NO side
                result = await self.client.place_order(
                    market_id=f"{ticker}:no",
                    side=Side.BUY,
                    price=price,
                    size=contracts * price,
                )

                if "error" in result:
                    logger.warning(f"Order error {ticker}: {result.get('error')}")
                    continue

                order = result.get("order", {})
                filled = int(float(order.get("fill_count", 0) or 0))

                if filled > 0:
                    self.trade_counter += 1
                    trade_id = f"T{self.trade_counter:04d}"

                    self.positions[ticker] = {
                        "id": trade_id,
                        "ticker": ticker,
                        "side": "no",
                        "contracts": filled,
                        "entry_price": price,
                        "true_prob": opp["true_no_prob"],
                        "edge": opp["edge"],
                    }

                    trade = {
                        "id": trade_id,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "asset": opp["title"][:30],
                        "ticker": ticker,
                        "side": "NO",
                        "action": "BUY",
                        "contracts": filled,
                        "price": price,
                        "edge": opp["edge"],
                        "status": "open",
                        "pnl": None,
                    }
                    self.state.recent_trades.append(trade)
                    self.state.total_trades += 1

                    logger.info(
                        f"FILLED: NO {filled}x @ {price*100:.0f}¢ | "
                        f"edge:{opp['edge']*100:.1f}¢ | {ticker[:30]}"
                    )

                await asyncio.sleep(0.2)

            except Exception as e:
                logger.error(f"Order placement error {ticker}: {e}")

    async def _check_settlements(self):
        """Check for settled positions."""
        to_remove = []

        for ticker, pos in list(self.positions.items()):
            try:
                resp = await self.client._request("GET", f"/markets/{ticker}")
                if resp.status_code != 200:
                    continue

                m = resp.json().get("market", {})
                status = m.get("status", "")
                result = m.get("result", "")

                if status in ("settled", "finalized") and result:
                    to_remove.append(ticker)
                    won = result.lower() == pos["side"]

                    if won:
                        pnl = pos["contracts"] * (1.0 - pos["entry_price"])
                        self.state.wins += 1
                        trade_status = "won"
                        logger.info(f"WIN: {ticker[:30]} | +${pnl:.2f}")
                    else:
                        pnl = -pos["contracts"] * pos["entry_price"]
                        self.state.losses += 1
                        trade_status = "lost"
                        logger.info(f"LOSS: {ticker[:30]} | -${abs(pnl):.2f}")

                    # Update trade in recent_trades
                    for trade in self.state.recent_trades:
                        if trade["id"] == pos["id"]:
                            trade["status"] = trade_status
                            trade["pnl"] = pnl
                            break

                await asyncio.sleep(0.1)

            except Exception as e:
                logger.error(f"Settlement check error: {e}")

        for ticker in to_remove:
            del self.positions[ticker]

    async def _broadcast_state(self):
        """Broadcast state to all connected WebSocket clients."""
        if not self.websockets:
            return

        message = json.dumps({
            "type": "state",
            "data": self.state.to_dict()
        })

        disconnected = []
        for ws in self.websockets:
            try:
                await ws.send_text(message)
            except:
                disconnected.append(ws)

        for ws in disconnected:
            self.websockets.remove(ws)


# =============================================================================
# FASTAPI APP
# =============================================================================

app = FastAPI(title="SafeCompounder Trading Dashboard")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

engine = TradingEngine()


@app.get("/api/state")
async def get_state():
    """Get current trading state."""
    return engine.state.to_dict()


@app.post("/api/start")
async def start_trading():
    """Start the trading engine."""
    await engine.start()
    return {"status": "started"}


@app.post("/api/stop")
async def stop_trading():
    """Stop the trading engine."""
    await engine.stop()
    return {"status": "stopped"}


@app.post("/api/reset")
async def reset_stats():
    """Reset statistics."""
    engine.state.wins = 0
    engine.state.losses = 0
    engine.state.total_trades = 0
    engine.state.recent_trades = []
    engine.state.equity_history = []
    engine.state.initial_balance = engine.state.balance
    engine.state.pnl = 0
    await engine._broadcast_state()
    return {"status": "reset"}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket for real-time updates."""
    await websocket.accept()
    engine.websockets.append(websocket)

    # Send initial state
    await websocket.send_text(json.dumps({
        "type": "state",
        "data": engine.state.to_dict()
    }))

    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        if websocket in engine.websockets:
            engine.websockets.remove(websocket)


@app.on_event("startup")
async def startup():
    """Initialize on startup."""
    await engine.connect()


@app.on_event("shutdown")
async def shutdown():
    """Cleanup on shutdown."""
    await engine.stop()


# Serve frontend
frontend_path = Path(__file__).parent.parent / "frontend"

@app.get("/")
async def serve_frontend():
    """Serve the dashboard frontend."""
    return FileResponse(str(frontend_path / "index.html"))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8888)
    args = parser.parse_args()
    uvicorn.run(app, host="0.0.0.0", port=args.port)
