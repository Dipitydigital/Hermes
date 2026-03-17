"""
Market data models — type-safe representations of Polymarket entities.
"""

from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
from enum import Enum


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class Outcome(str, Enum):
    YES = "YES"
    NO = "NO"


class MarketStatus(str, Enum):
    ACTIVE = "active"
    CLOSED = "closed"
    RESOLVED = "resolved"


class Market(BaseModel):
    """A prediction market (Polymarket, Kalshi, or other exchange)."""
    condition_id: str
    question: str
    slug: str = ""
    description: str = ""
    category: str = ""
    end_date: Optional[datetime] = None
    yes_token_id: str = ""
    no_token_id: str = ""
    yes_price: float = 0.5
    no_price: float = 0.5
    volume: float = 0.0
    liquidity: float = 0.0
    status: MarketStatus = MarketStatus.ACTIVE
    neg_risk: bool = False
    tags: list[str] = Field(default_factory=list)
    platform: str = "polymarket"  # "polymarket", "kalshi", etc.

    @property
    def implied_probability(self) -> float:
        """Current implied probability of YES outcome."""
        return self.yes_price

    @property
    def spread(self) -> float:
        """Spread between YES + NO prices (should sum to ~1.0)."""
        return abs((self.yes_price + self.no_price) - 1.0)

    def is_mispriced(self, threshold: float = 0.02) -> bool:
        """Check if YES + NO don't sum to ~1.0 (potential arb)."""
        return self.spread > threshold


class OrderBookLevel(BaseModel):
    """Single level in the orderbook."""
    price: float
    size: float


class OrderBook(BaseModel):
    """Full orderbook for a market token."""
    token_id: str
    bids: list[OrderBookLevel] = Field(default_factory=list)
    asks: list[OrderBookLevel] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=datetime.utcnow)

    @property
    def best_bid(self) -> Optional[float]:
        return self.bids[0].price if self.bids else None

    @property
    def best_ask(self) -> Optional[float]:
        return self.asks[0].price if self.asks else None

    @property
    def mid_price(self) -> Optional[float]:
        if self.best_bid and self.best_ask:
            return (self.best_bid + self.best_ask) / 2
        return None

    @property
    def bid_ask_spread(self) -> Optional[float]:
        if self.best_bid and self.best_ask:
            return self.best_ask - self.best_bid
        return None


class TradeSignal(BaseModel):
    """A signal from a strategy to execute a trade."""
    strategy: str
    market_id: str
    token_id: str
    side: Side
    confidence: float = Field(ge=0.0, le=1.0)
    model_probability: float = Field(ge=0.0, le=1.0)
    market_price: float = Field(ge=0.0, le=1.0)
    edge: float = 0.0  # model_prob - market_price
    suggested_size: float = 0.0  # USDC/USD amount
    reasoning: str = ""
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    platform: str = "polymarket"  # "polymarket", "kalshi", etc.

    @property
    def expected_value(self) -> float:
        """Expected value of this trade per dollar."""
        if self.side == Side.BUY:
            # Buy at market_price, win 1.0 with prob model_probability
            return (self.model_probability * 1.0) - self.market_price
        else:
            # Sell at market_price, lose if outcome happens
            return self.market_price - self.model_probability


class TradeResult(BaseModel):
    """Result of an executed (or paper) trade."""
    id: str = ""
    signal: TradeSignal
    executed: bool = False
    fill_price: float = 0.0
    fill_size: float = 0.0
    order_id: str = ""
    error: str = ""
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    is_paper: bool = True

    @property
    def cost(self) -> float:
        """Total cost of this trade in USDC."""
        return self.fill_price * self.fill_size

    @property
    def potential_profit(self) -> float:
        """Maximum profit if the bet resolves in our favor."""
        if self.signal.side == Side.BUY:
            return self.fill_size * (1.0 - self.fill_price)
        return self.fill_size * self.fill_price


class Position(BaseModel):
    """An open position on a market."""
    market_id: str
    token_id: str
    side: str  # "YES" or "NO"
    size: float
    avg_entry_price: float
    current_price: float = 0.0
    unrealized_pnl: float = 0.0
    realized_pnl: float = 0.0

    @property
    def market_value(self) -> float:
        return self.size * self.current_price

    @property
    def cost_basis(self) -> float:
        return self.size * self.avg_entry_price


class DailyReport(BaseModel):
    """Daily performance summary."""
    date: str
    starting_bankroll: float
    ending_bankroll: float
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    total_profit: float = 0.0
    total_loss: float = 0.0
    net_pnl: float = 0.0
    win_rate: float = 0.0
    best_trade: float = 0.0
    worst_trade: float = 0.0
    strategies_used: dict[str, int] = Field(default_factory=dict)

    @property
    def roi_pct(self) -> float:
        if self.starting_bankroll == 0:
            return 0.0
        return (self.net_pnl / self.starting_bankroll) * 100
