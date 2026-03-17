"""
SQLite persistence layer — stores all trade history, positions, and daily stats.
Async-first using aiosqlite. Auto-creates tables on first run.
"""

import aiosqlite
import json
from datetime import datetime, date
from pathlib import Path
from typing import Optional
from core.market import TradeResult, TradeSignal, Side, DailyReport


DB_PATH = Path("hermes.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    strategy TEXT NOT NULL,
    market_id TEXT NOT NULL,
    token_id TEXT NOT NULL,
    side TEXT NOT NULL,
    confidence REAL NOT NULL,
    model_probability REAL NOT NULL,
    market_price REAL NOT NULL,
    edge REAL NOT NULL,
    fill_price REAL NOT NULL,
    fill_size REAL NOT NULL,
    cost REAL NOT NULL,
    order_id TEXT DEFAULT '',
    is_paper INTEGER DEFAULT 1,
    resolved INTEGER DEFAULT 0,
    outcome TEXT DEFAULT '',
    pnl REAL DEFAULT 0.0,
    reasoning TEXT DEFAULT '',
    error TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS positions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    market_id TEXT NOT NULL,
    token_id TEXT NOT NULL,
    side TEXT NOT NULL,
    size REAL NOT NULL,
    avg_entry_price REAL NOT NULL,
    opened_at TEXT NOT NULL,
    closed_at TEXT DEFAULT '',
    realized_pnl REAL DEFAULT 0.0,
    is_open INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS daily_stats (
    date TEXT PRIMARY KEY,
    starting_bankroll REAL NOT NULL,
    ending_bankroll REAL NOT NULL,
    total_trades INTEGER DEFAULT 0,
    winning_trades INTEGER DEFAULT 0,
    losing_trades INTEGER DEFAULT 0,
    net_pnl REAL DEFAULT 0.0,
    strategies_json TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS bankroll_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    bankroll REAL NOT NULL,
    change REAL DEFAULT 0.0,
    reason TEXT DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_trades_strategy ON trades(strategy);
CREATE INDEX IF NOT EXISTS idx_trades_date ON trades(timestamp);
CREATE INDEX IF NOT EXISTS idx_positions_open ON positions(is_open);
"""


class Database:
    """Async SQLite database for Hermes trade data."""

    def __init__(self, db_path: str = str(DB_PATH)):
        self.db_path = db_path
        self._db: Optional[aiosqlite.Connection] = None

    async def connect(self):
        """Connect to database and ensure schema exists."""
        self._db = await aiosqlite.connect(self.db_path)
        self._db.row_factory = aiosqlite.Row
        await self._db.executescript(SCHEMA)
        await self._db.commit()

    async def close(self):
        if self._db:
            await self._db.close()

    async def record_trade(self, result: TradeResult) -> int:
        """Record an executed trade."""
        cursor = await self._db.execute(
            """INSERT INTO trades
            (timestamp, strategy, market_id, token_id, side, confidence,
             model_probability, market_price, edge, fill_price, fill_size,
             cost, order_id, is_paper, reasoning, error)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                result.timestamp.isoformat(),
                result.signal.strategy,
                result.signal.market_id,
                result.signal.token_id,
                result.signal.side.value,
                result.signal.confidence,
                result.signal.model_probability,
                result.signal.market_price,
                result.signal.edge,
                result.fill_price,
                result.fill_size,
                result.cost,
                result.order_id,
                1 if result.is_paper else 0,
                result.signal.reasoning,
                result.error,
            ),
        )
        await self._db.commit()
        return cursor.lastrowid

    async def get_today_stats(self) -> dict:
        """Get today's trading statistics."""
        today = date.today().isoformat()
        cursor = await self._db.execute(
            """SELECT
                COUNT(*) as total_trades,
                SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) as wins,
                SUM(CASE WHEN pnl < 0 THEN 1 ELSE 0 END) as losses,
                SUM(CASE WHEN pnl > 0 THEN pnl ELSE 0 END) as total_profit,
                SUM(CASE WHEN pnl < 0 THEN pnl ELSE 0 END) as total_loss,
                SUM(pnl) as net_pnl,
                MAX(pnl) as best_trade,
                MIN(pnl) as worst_trade
            FROM trades
            WHERE DATE(timestamp) = ?""",
            (today,),
        )
        row = await cursor.fetchone()
        if row:
            total = row["total_trades"] or 0
            wins = row["wins"] or 0
            return {
                "total_trades": total,
                "wins": wins,
                "losses": row["losses"] or 0,
                "total_profit": row["total_profit"] or 0.0,
                "total_loss": row["total_loss"] or 0.0,
                "net_pnl": row["net_pnl"] or 0.0,
                "win_rate": (wins / total * 100) if total > 0 else 0.0,
                "best_trade": row["best_trade"] or 0.0,
                "worst_trade": row["worst_trade"] or 0.0,
            }
        return {"total_trades": 0, "wins": 0, "losses": 0, "net_pnl": 0.0}

    async def get_today_loss(self) -> float:
        """Get total loss for today (for daily loss limit check)."""
        today = date.today().isoformat()
        cursor = await self._db.execute(
            "SELECT SUM(pnl) FROM trades WHERE DATE(timestamp) = ? AND pnl < 0",
            (today,),
        )
        row = await cursor.fetchone()
        return abs(row[0]) if row and row[0] else 0.0

    async def get_market_exposure(self, market_id: str) -> float:
        """Get total USDC exposure to a specific market."""
        cursor = await self._db.execute(
            """SELECT SUM(size * avg_entry_price) FROM positions
            WHERE market_id = ? AND is_open = 1""",
            (market_id,),
        )
        row = await cursor.fetchone()
        return row[0] if row and row[0] else 0.0

    async def get_all_trades(self, limit: int = 100) -> list[dict]:
        """Get recent trades."""
        cursor = await self._db.execute(
            "SELECT * FROM trades ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def log_bankroll(self, bankroll: float, change: float = 0.0, reason: str = ""):
        """Log a bankroll snapshot."""
        await self._db.execute(
            "INSERT INTO bankroll_log (timestamp, bankroll, change, reason) VALUES (?, ?, ?, ?)",
            (datetime.utcnow().isoformat(), bankroll, change, reason),
        )
        await self._db.commit()

    async def resolve_trade(self, trade_id: int, outcome: str, pnl: float):
        """Mark a trade as resolved with its PnL."""
        await self._db.execute(
            "UPDATE trades SET resolved = 1, outcome = ?, pnl = ? WHERE id = ?",
            (outcome, pnl, trade_id),
        )
        await self._db.commit()
