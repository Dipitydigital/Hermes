"""
Google Sheets Reporting — syncs trade data, daily P&L, and projections
to a Google Spreadsheet for Morgan to track performance.

Spreadsheet structure:
- Sheet 1: "Trades" — every executed trade with full details
- Sheet 2: "Daily Summary" — one row per day with aggregate stats
- Sheet 3: "Bankroll" — running bankroll chart data
- Sheet 4: "Strategy Performance" — per-strategy win rates and P&L
- Sheet 5: "Projections" — compound growth projections based on actuals

Setup:
1. Create a Google Cloud project
2. Enable Google Sheets API
3. Create OAuth 2.0 credentials (Desktop app)
4. Download credentials JSON to config/google_credentials.json
5. First run will open browser for auth, saves token.json
"""

import logging
from datetime import datetime, date
from pathlib import Path
from typing import Optional

logger = logging.getLogger("hermes.sheets")


class SheetsReporter:
    """
    Syncs Hermes trading data to Google Sheets.
    
    Call update_trade() after each execution and
    update_daily_summary() at end of each day.
    """

    SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

    def __init__(self, credentials_path: str, spreadsheet_id: str):
        self.credentials_path = credentials_path
        self.spreadsheet_id = spreadsheet_id
        self._service = None
        self._initialized = False

    async def connect(self):
        """Authenticate and connect to Google Sheets API."""
        try:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
            from google_auth_oauthlib.flow import InstalledAppFlow
            from googleapiclient.discovery import build

            creds = None
            token_path = Path("config/token.json")

            if token_path.exists():
                creds = Credentials.from_authorized_user_file(
                    str(token_path), self.SCOPES
                )

            if not creds or not creds.valid:
                if creds and creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                else:
                    flow = InstalledAppFlow.from_client_secrets_file(
                        self.credentials_path, self.SCOPES
                    )
                    creds = flow.run_local_server(port=0)
                token_path.write_text(creds.to_json())

            self._service = build("sheets", "v4", credentials=creds)
            self._initialized = True
            logger.info("Connected to Google Sheets API")

            # Ensure sheets exist with headers
            await self._ensure_sheet_structure()

        except ImportError:
            logger.warning(
                "Google API libraries not installed — Sheets reporting disabled. "
                "pip install google-api-python-client google-auth-oauthlib"
            )
        except FileNotFoundError:
            logger.warning(
                f"Credentials file not found at {self.credentials_path} — "
                "Sheets reporting disabled"
            )
        except Exception as e:
            logger.error(f"Sheets connection failed: {e}")

    async def _ensure_sheet_structure(self):
        """Create sheets and headers if they don't exist."""
        if not self._service:
            return

        try:
            sheet = self._service.spreadsheets()

            # Check existing sheets
            meta = sheet.get(spreadsheetId=self.spreadsheet_id).execute()
            existing = [s["properties"]["title"] for s in meta.get("sheets", [])]

            # Define required sheets and their headers
            required = {
                "Trades": [
                    "Timestamp", "Strategy", "Market ID", "Side", "Confidence",
                    "Model Prob", "Market Price", "Edge", "Fill Price",
                    "Fill Size", "Cost", "P&L", "Outcome", "Paper?", "Reasoning"
                ],
                "Daily Summary": [
                    "Date", "Starting Bank", "Ending Bank", "Net P&L", "ROI %",
                    "Total Trades", "Wins", "Losses", "Win Rate %",
                    "Best Trade", "Worst Trade"
                ],
                "Bankroll": [
                    "Timestamp", "Bankroll", "Change", "Reason"
                ],
                "Strategy Performance": [
                    "Strategy", "Total Trades", "Wins", "Losses", "Win Rate %",
                    "Total P&L", "Avg Edge", "Avg Confidence"
                ],
                "Projections": [
                    "Day", "Projected Bankroll (Conservative)",
                    "Projected Bankroll (Base)", "Projected Bankroll (Optimistic)",
                    "Actual Bankroll"
                ],
            }

            # Create missing sheets
            requests = []
            for title in required:
                if title not in existing:
                    requests.append({
                        "addSheet": {"properties": {"title": title}}
                    })

            if requests:
                sheet.batchUpdate(
                    spreadsheetId=self.spreadsheet_id,
                    body={"requests": requests},
                ).execute()

            # Add headers to empty sheets
            for title, headers in required.items():
                range_name = f"'{title}'!A1:{chr(64 + len(headers))}1"
                result = sheet.values().get(
                    spreadsheetId=self.spreadsheet_id,
                    range=range_name,
                ).execute()

                if not result.get("values"):
                    sheet.values().update(
                        spreadsheetId=self.spreadsheet_id,
                        range=range_name,
                        valueInputOption="RAW",
                        body={"values": [headers]},
                    ).execute()

            logger.info("Sheet structure verified")

        except Exception as e:
            logger.error(f"Failed to setup sheet structure: {e}")

    async def append_trade(self, trade_data: dict):
        """Append a trade row to the Trades sheet."""
        if not self._initialized:
            return

        try:
            row = [
                trade_data.get("timestamp", datetime.utcnow().isoformat()),
                trade_data.get("strategy", ""),
                trade_data.get("market_id", "")[:20],
                trade_data.get("side", ""),
                round(trade_data.get("confidence", 0), 3),
                round(trade_data.get("model_probability", 0), 3),
                round(trade_data.get("market_price", 0), 3),
                round(trade_data.get("edge", 0), 4),
                round(trade_data.get("fill_price", 0), 3),
                round(trade_data.get("fill_size", 0), 2),
                round(trade_data.get("cost", 0), 2),
                round(trade_data.get("pnl", 0), 2),
                trade_data.get("outcome", "pending"),
                "Yes" if trade_data.get("is_paper") else "No",
                trade_data.get("reasoning", "")[:100],
            ]

            self._service.spreadsheets().values().append(
                spreadsheetId=self.spreadsheet_id,
                range="'Trades'!A:O",
                valueInputOption="RAW",
                insertDataOption="INSERT_ROWS",
                body={"values": [row]},
            ).execute()

        except Exception as e:
            logger.error(f"Failed to append trade to Sheets: {e}")

    async def update_daily_summary(self, summary: dict):
        """Append or update today's daily summary row."""
        if not self._initialized:
            return

        try:
            row = [
                summary.get("date", date.today().isoformat()),
                round(summary.get("starting_bankroll", 0), 2),
                round(summary.get("ending_bankroll", 0), 2),
                round(summary.get("net_pnl", 0), 2),
                round(summary.get("roi_pct", 0), 2),
                summary.get("total_trades", 0),
                summary.get("wins", 0),
                summary.get("losses", 0),
                round(summary.get("win_rate", 0), 1),
                round(summary.get("best_trade", 0), 2),
                round(summary.get("worst_trade", 0), 2),
            ]

            self._service.spreadsheets().values().append(
                spreadsheetId=self.spreadsheet_id,
                range="'Daily Summary'!A:K",
                valueInputOption="RAW",
                insertDataOption="INSERT_ROWS",
                body={"values": [row]},
            ).execute()

        except Exception as e:
            logger.error(f"Failed to update daily summary: {e}")

    async def log_bankroll(self, bankroll: float, change: float = 0.0, reason: str = ""):
        """Log bankroll change to the Bankroll sheet."""
        if not self._initialized:
            return

        try:
            row = [
                datetime.utcnow().isoformat(),
                round(bankroll, 2),
                round(change, 2),
                reason,
            ]

            self._service.spreadsheets().values().append(
                spreadsheetId=self.spreadsheet_id,
                range="'Bankroll'!A:D",
                valueInputOption="RAW",
                insertDataOption="INSERT_ROWS",
                body={"values": [row]},
            ).execute()

        except Exception as e:
            logger.error(f"Failed to log bankroll: {e}")

    async def update_projections(self, current_bankroll: float, daily_roi_pct: float):
        """
        Generate 30-day projections based on actual performance.
        Three scenarios: conservative (50% of actual), base, optimistic (150%).
        """
        if not self._initialized:
            return

        try:
            rows = []
            for day in range(1, 31):
                conservative = current_bankroll * (1 + daily_roi_pct * 0.005) ** day
                base = current_bankroll * (1 + daily_roi_pct * 0.01) ** day
                optimistic = current_bankroll * (1 + daily_roi_pct * 0.015) ** day
                rows.append([
                    day,
                    round(conservative, 2),
                    round(base, 2),
                    round(optimistic, 2),
                    "",  # Actual filled in daily
                ])

            # Clear and rewrite projections
            self._service.spreadsheets().values().update(
                spreadsheetId=self.spreadsheet_id,
                range="'Projections'!A2:E31",
                valueInputOption="RAW",
                body={"values": rows},
            ).execute()

        except Exception as e:
            logger.error(f"Failed to update projections: {e}")
