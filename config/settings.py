"""
Hermes configuration — loaded from .env + environment variables.
Uses pydantic-settings for type safety and validation.
"""

from pydantic_settings import BaseSettings
from pydantic import Field
from typing import Optional
from pathlib import Path


class Settings(BaseSettings):
    """All configuration for Hermes, loaded from .env file."""

    # -- Polymarket Credentials -----------------------------------------------
    poly_private_key: str = Field(..., description="Wallet private key")
    poly_funder_address: str = Field("", description="Funder/proxy wallet address")
    poly_builder_api_key: Optional[str] = None
    poly_builder_api_secret: Optional[str] = None
    poly_builder_api_passphrase: Optional[str] = None

    # -- Polymarket Endpoints -------------------------------------------------
    poly_clob_url: str = "https://clob.polymarket.com"
    poly_ws_url: str = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
    poly_gamma_url: str = "https://gamma-api.polymarket.com"
    poly_chain_id: int = 137

    # -- Anthropic API --------------------------------------------------------
    anthropic_api_key: str = Field("", description="Claude API key for news sniping")

    # -- Google APIs ----------------------------------------------------------
    google_credentials_path: str = "config/google_credentials.json"
    google_spreadsheet_id: str = ""

    # -- Email ----------------------------------------------------------------
    report_email_to: str = ""
    report_email_from: str = ""

    # -- Trading Configuration ------------------------------------------------
    bankroll: float = 100.0
    max_bet_pct: float = 0.02
    daily_loss_limit_pct: float = 0.10
    max_market_exposure_pct: float = 0.05
    min_confidence: float = 0.65
    trading_mode: str = "paper"  # "paper" or "live"

    # -- Strategy: News Sniper ------------------------------------------------
    news_min_edge: float = 0.08
    news_feed_urls: str = ""

    # -- Strategy: Epoch Sniper -----------------------------------------------
    epoch_min_price: float = 0.85
    epoch_max_price: float = 0.99
    epoch_window_seconds: int = 20
    epoch_coins: str = "BTC,ETH,SOL"

    # -- Strategy: Reality Arb ------------------------------------------------
    sports_api_key: str = ""
    sports_api_url: str = ""

    # -- Kalshi Credentials ---------------------------------------------------
    kalshi_api_key: str = Field("", description="Kalshi API key ID")
    kalshi_private_key_path: str = Field(
        "config/kalshi_private_key.pem",
        description="Path to RSA private key PEM file for Kalshi auth",
    )
    kalshi_api_url: str = ""  # Empty = auto (demo for paper, prod for live)
    kalshi_enabled: bool = False  # Set True to activate Kalshi strategies

    # -- Logging --------------------------------------------------------------
    log_level: str = "INFO"
    log_file: str = "hermes.log"

    # -- Chronos Configuration ------------------------------------------------
    chronos_enabled: bool = False
    chronos_tier1_threshold: float = 0.5
    chronos_min_sources: int = 3
    chronos_min_regions: int = 2

    # Chronos Phase Thresholds
    chronos_phase_aggressive_max: float = 500.0
    chronos_phase_growth_max: float = 5000.0

    # Supabase (PostgreSQL)
    supabase_url: str = ""
    supabase_key: str = ""
    supabase_service_key: str = ""

    # Twitter/X API
    twitter_enabled: bool = False
    twitter_bearer_token: str = ""

    # Dashboard
    dashboard_enabled: bool = True
    dashboard_port: int = 8080

    # -- Computed Properties --------------------------------------------------
    @property
    def max_bet_size(self) -> float:
        """Maximum bet size in USDC based on current bankroll."""
        return self.bankroll * self.max_bet_pct

    @property
    def daily_loss_limit(self) -> float:
        """Maximum daily loss in USDC before auto-pause."""
        return self.bankroll * self.daily_loss_limit_pct

    @property
    def epoch_coin_list(self) -> list[str]:
        return [c.strip() for c in self.epoch_coins.split(",") if c.strip()]

    @property
    def news_feed_url_list(self) -> list[str]:
        return [u.strip() for u in self.news_feed_urls.split(",") if u.strip()]

    @property
    def is_paper(self) -> bool:
        return self.trading_mode.lower() == "paper"

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }


def load_settings() -> Settings:
    """Load settings from .env file and environment."""
    env_path = Path(".env")
    if not env_path.exists():
        # Try config directory
        env_path = Path("config/.env")
    return Settings(_env_file=str(env_path) if env_path.exists() else None)
