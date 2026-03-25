"""
FastAPI server for Chronos dashboard.

Provides REST endpoints and WebSocket for real-time updates.
"""

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Optional, List
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

from chronos.config import load_chronos_settings, Phase
from chronos.db.supabase_client import SupabaseClient

logger = logging.getLogger("chronos.dashboard")

# Shared state (populated by main Hermes process)
_state = {
    "portfolio_value": 50.0,
    "phase": "AGGRESSIVE",
    "daily_pnl": 0.0,
    "open_positions": 0,
    "signals": [],
    "clusters": [],
    "circuit_breakers": {},
    "feed_stats": {},
}

# WebSocket connections
_connections: List[WebSocket] = []


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler."""
    settings = load_chronos_settings()
    app.state.settings = settings
    app.state.db = SupabaseClient(settings)
    await app.state.db.connect()
    logger.info("Dashboard API started")
    yield
    logger.info("Dashboard API shutdown")


app = FastAPI(
    title="Chronos Dashboard",
    description="Real-time monitoring for Chronos trading strategy",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS for frontend dev
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# =============================================================================
# Pydantic Models
# =============================================================================

class PortfolioStatus(BaseModel):
    portfolio_value: float
    phase: str
    phase_progress: float
    daily_pnl: float
    open_positions: int
    peak_value: float
    drawdown_pct: float


class SignalResponse(BaseModel):
    id: str
    cluster_id: str
    market_id: str
    market_question: str
    side: str
    edge: float
    confidence: float
    event_type: str
    outcome_status: str
    created_at: str


class ClusterResponse(BaseModel):
    id: str
    headline: str
    source_count: int
    regions: List[str]
    convergence_score: float
    escalated: bool
    first_seen: str


class CircuitBreakerStatus(BaseModel):
    name: str
    status: str
    current: float
    threshold: float
    message: str


class DashboardState(BaseModel):
    portfolio: PortfolioStatus
    signals: List[SignalResponse]
    clusters: List[ClusterResponse]
    circuit_breakers: List[CircuitBreakerStatus]
    feed_stats: dict


# =============================================================================
# REST Endpoints
# =============================================================================

@app.get("/")
async def root():
    """Serve dashboard frontend."""
    return {"message": "Chronos Dashboard API", "docs": "/docs"}


@app.get("/api/status")
async def get_status() -> dict:
    """Get current system status."""
    return {
        "status": "running",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "portfolio_value": _state["portfolio_value"],
        "phase": _state["phase"],
    }


@app.get("/api/portfolio")
async def get_portfolio() -> PortfolioStatus:
    """Get current portfolio status."""
    return PortfolioStatus(
        portfolio_value=_state["portfolio_value"],
        phase=_state["phase"],
        phase_progress=0.5,  # TODO: Calculate from state
        daily_pnl=_state["daily_pnl"],
        open_positions=_state["open_positions"],
        peak_value=_state.get("peak_value", _state["portfolio_value"]),
        drawdown_pct=0.0,
    )


@app.get("/api/portfolio/history")
async def get_portfolio_history(hours: int = 24) -> List[dict]:
    """Get portfolio value history."""
    db: SupabaseClient = app.state.db
    return await db.get_portfolio_history(hours)


@app.get("/api/signals")
async def get_signals(limit: int = 50) -> List[dict]:
    """Get recent signals."""
    db: SupabaseClient = app.state.db
    return await db.get_recent_signals(limit)


@app.get("/api/clusters")
async def get_clusters(escalated_only: bool = False, limit: int = 20) -> List[dict]:
    """Get recent event clusters."""
    db: SupabaseClient = app.state.db
    return await db.get_recent_clusters(escalated_only, limit)


@app.get("/api/circuit-breakers")
async def get_circuit_breakers() -> dict:
    """Get circuit breaker status."""
    return _state.get("circuit_breakers", {})


@app.get("/api/feeds")
async def get_feed_stats() -> dict:
    """Get feed statistics."""
    return _state.get("feed_stats", {})


@app.get("/api/transitions")
async def get_phase_transitions(limit: int = 20) -> List[dict]:
    """Get phase transition history."""
    db: SupabaseClient = app.state.db
    return await db.get_transitions(limit)


@app.get("/api/db-stats")
async def get_db_stats() -> dict:
    """Get database table statistics."""
    db: SupabaseClient = app.state.db
    return await db.get_stats()


# =============================================================================
# WebSocket for Real-time Updates
# =============================================================================

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint for real-time updates."""
    await websocket.accept()
    _connections.append(websocket)
    logger.info(f"WebSocket connected. Total: {len(_connections)}")

    try:
        # Send initial state
        await websocket.send_json({
            "type": "init",
            "data": _state,
        })

        # Keep connection alive and listen for messages
        while True:
            try:
                data = await asyncio.wait_for(
                    websocket.receive_text(),
                    timeout=30.0,
                )
                # Handle client messages if needed
                msg = json.loads(data)
                if msg.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})

            except asyncio.TimeoutError:
                # Send heartbeat
                await websocket.send_json({"type": "heartbeat"})

    except WebSocketDisconnect:
        logger.info("WebSocket disconnected")
    finally:
        if websocket in _connections:
            _connections.remove(websocket)


async def broadcast_update(update_type: str, data: dict):
    """Broadcast update to all connected WebSocket clients."""
    if not _connections:
        return

    message = json.dumps({
        "type": update_type,
        "data": data,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })

    disconnected = []
    for ws in _connections:
        try:
            await ws.send_text(message)
        except Exception:
            disconnected.append(ws)

    for ws in disconnected:
        _connections.remove(ws)


# =============================================================================
# State Update Functions (called by Hermes main process)
# =============================================================================

def update_portfolio(portfolio_value: float, phase: str, daily_pnl: float, open_positions: int):
    """Update portfolio state."""
    _state["portfolio_value"] = portfolio_value
    _state["phase"] = phase
    _state["daily_pnl"] = daily_pnl
    _state["open_positions"] = open_positions

    if portfolio_value > _state.get("peak_value", 0):
        _state["peak_value"] = portfolio_value


def update_circuit_breakers(breakers: dict):
    """Update circuit breaker state."""
    _state["circuit_breakers"] = breakers


def update_feed_stats(stats: dict):
    """Update feed statistics."""
    _state["feed_stats"] = stats


def add_signal(signal: dict):
    """Add a new signal to the state."""
    _state["signals"].insert(0, signal)
    _state["signals"] = _state["signals"][:100]  # Keep last 100


def add_cluster(cluster: dict):
    """Add a new cluster to the state."""
    _state["clusters"].insert(0, cluster)
    _state["clusters"] = _state["clusters"][:50]  # Keep last 50


# =============================================================================
# Run Server
# =============================================================================

if __name__ == "__main__":
    import uvicorn

    settings = load_chronos_settings()
    uvicorn.run(
        "dashboard.api.main:app",
        host=settings.dashboard_host,
        port=settings.dashboard_port,
        reload=True,
    )
