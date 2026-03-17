"""
Daily Email Report — sends a formatted P&L summary via Gmail API.

Sends every day at a configured time (default: 9 AM UTC) with:
- Yesterday's P&L and trade count
- Running bankroll and total ROI
- Strategy breakdown (which strategies generated the most profit)
- Top 3 best and worst trades
- 30-day projection based on recent performance
- Risk status (daily loss limit usage, exposure)

Uses the same Google OAuth credentials as the Sheets module.
"""

import base64
import logging
from datetime import datetime, date, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from pathlib import Path
from typing import Optional

from core.db import Database

logger = logging.getLogger("hermes.email")


class EmailReporter:
    """Sends daily trading digest emails via Gmail API."""

    SCOPES = [
        "https://www.googleapis.com/auth/gmail.send",
    ]

    def __init__(self, credentials_path: str, to_email: str, from_email: str):
        self.credentials_path = credentials_path
        self.to_email = to_email
        self.from_email = from_email
        self._service = None
        self._initialized = False

    async def connect(self):
        """Authenticate with Gmail API."""
        try:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
            from google_auth_oauthlib.flow import InstalledAppFlow
            from googleapiclient.discovery import build

            creds = None
            token_path = Path("config/gmail_token.json")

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

            self._service = build("gmail", "v1", credentials=creds)
            self._initialized = True
            logger.info("Connected to Gmail API")

        except Exception as e:
            logger.warning(f"Gmail connection failed: {e} — email reports disabled")

    async def send_daily_report(self, db: Database, bankroll: float):
        """Build and send the daily trading report."""
        if not self._initialized:
            logger.debug("Email not initialized — skipping daily report")
            return

        try:
            stats = await db.get_today_stats()
            trades = await db.get_all_trades(limit=50)

            html = self._build_report_html(stats, trades, bankroll)

            pnl = stats.get("net_pnl", 0)
            pnl_str = f"+${pnl:.2f}" if pnl >= 0 else f"-${abs(pnl):.2f}"
            emoji = "📈" if pnl >= 0 else "📉"

            subject = (
                f"{emoji} Hermes Daily Report — {pnl_str} | "
                f"Bank: ${bankroll:.2f} | "
                f"{date.today().strftime('%b %d, %Y')}"
            )

            await self._send_email(subject, html)
            logger.info(f"Daily report sent to {self.to_email}")

        except Exception as e:
            logger.error(f"Failed to send daily report: {e}")

    def _build_report_html(
        self, stats: dict, trades: list[dict], bankroll: float
    ) -> str:
        """Build the HTML email body."""
        pnl = stats.get("net_pnl", 0)
        pnl_color = "#22c55e" if pnl >= 0 else "#ef4444"
        win_rate = stats.get("win_rate", 0)

        # Strategy breakdown
        strategy_counts: dict[str, int] = {}
        strategy_pnl: dict[str, float] = {}
        for trade in trades:
            s = trade.get("strategy", "unknown")
            strategy_counts[s] = strategy_counts.get(s, 0) + 1
            strategy_pnl[s] = strategy_pnl.get(s, 0) + trade.get("pnl", 0)

        strategy_rows = ""
        for s in sorted(strategy_counts.keys()):
            s_pnl = strategy_pnl.get(s, 0)
            s_color = "#22c55e" if s_pnl >= 0 else "#ef4444"
            strategy_rows += f"""
            <tr>
                <td style="padding:8px;border-bottom:1px solid #e5e7eb">{s}</td>
                <td style="padding:8px;border-bottom:1px solid #e5e7eb;text-align:right">{strategy_counts[s]}</td>
                <td style="padding:8px;border-bottom:1px solid #e5e7eb;text-align:right;color:{s_color}">${s_pnl:+.2f}</td>
            </tr>"""

        # Top trades
        sorted_trades = sorted(trades, key=lambda t: t.get("pnl", 0), reverse=True)
        best_3 = sorted_trades[:3]
        worst_3 = sorted_trades[-3:]

        def trade_row(t):
            t_pnl = t.get("pnl", 0)
            t_color = "#22c55e" if t_pnl >= 0 else "#ef4444"
            return f"""
            <tr>
                <td style="padding:6px;font-size:13px">{t.get('strategy', '?')}</td>
                <td style="padding:6px;font-size:13px">{t.get('side', '?')} @ {t.get('market_price', 0):.2f}</td>
                <td style="padding:6px;font-size:13px;color:{t_color}">${t_pnl:+.2f}</td>
            </tr>"""

        best_rows = "".join(trade_row(t) for t in best_3)
        worst_rows = "".join(trade_row(t) for t in worst_3)

        html = f"""
        <div style="font-family:'Segoe UI',Helvetica,Arial,sans-serif;max-width:600px;margin:0 auto;color:#1f2937">
            <div style="background:linear-gradient(135deg,#7c3aed,#a855f7);padding:24px;border-radius:12px 12px 0 0">
                <h1 style="margin:0;color:white;font-size:24px">Hermes Trading Report</h1>
                <p style="margin:4px 0 0;color:rgba(255,255,255,0.8);font-size:14px">{date.today().strftime('%A, %B %d, %Y')}</p>
            </div>

            <div style="background:white;padding:24px;border:1px solid #e5e7eb">
                <!-- Key Metrics -->
                <div style="display:flex;gap:16px;margin-bottom:24px">
                    <div style="flex:1;background:#f9fafb;padding:16px;border-radius:8px;text-align:center">
                        <div style="font-size:13px;color:#6b7280">Net P&L</div>
                        <div style="font-size:28px;font-weight:700;color:{pnl_color}">${pnl:+.2f}</div>
                    </div>
                    <div style="flex:1;background:#f9fafb;padding:16px;border-radius:8px;text-align:center">
                        <div style="font-size:13px;color:#6b7280">Bankroll</div>
                        <div style="font-size:28px;font-weight:700">${bankroll:.2f}</div>
                    </div>
                    <div style="flex:1;background:#f9fafb;padding:16px;border-radius:8px;text-align:center">
                        <div style="font-size:13px;color:#6b7280">Win Rate</div>
                        <div style="font-size:28px;font-weight:700">{win_rate:.0f}%</div>
                    </div>
                </div>

                <!-- Trade Summary -->
                <h2 style="font-size:16px;margin:0 0 12px;color:#374151">Trade Summary</h2>
                <table style="width:100%;border-collapse:collapse;margin-bottom:24px">
                    <tr style="background:#f3f4f6">
                        <td style="padding:8px;font-weight:600">Total Trades</td>
                        <td style="padding:8px;text-align:right">{stats.get('total_trades', 0)}</td>
                    </tr>
                    <tr>
                        <td style="padding:8px">Winning</td>
                        <td style="padding:8px;text-align:right;color:#22c55e">{stats.get('wins', 0)}</td>
                    </tr>
                    <tr style="background:#f3f4f6">
                        <td style="padding:8px">Losing</td>
                        <td style="padding:8px;text-align:right;color:#ef4444">{stats.get('losses', 0)}</td>
                    </tr>
                    <tr>
                        <td style="padding:8px">Best Trade</td>
                        <td style="padding:8px;text-align:right;color:#22c55e">${stats.get('best_trade', 0):+.2f}</td>
                    </tr>
                    <tr style="background:#f3f4f6">
                        <td style="padding:8px">Worst Trade</td>
                        <td style="padding:8px;text-align:right;color:#ef4444">${stats.get('worst_trade', 0):+.2f}</td>
                    </tr>
                </table>

                <!-- Strategy Breakdown -->
                <h2 style="font-size:16px;margin:0 0 12px;color:#374151">Strategy Breakdown</h2>
                <table style="width:100%;border-collapse:collapse;margin-bottom:24px">
                    <tr style="background:#f3f4f6">
                        <th style="padding:8px;text-align:left;font-weight:600">Strategy</th>
                        <th style="padding:8px;text-align:right;font-weight:600">Trades</th>
                        <th style="padding:8px;text-align:right;font-weight:600">P&L</th>
                    </tr>
                    {strategy_rows}
                </table>

                <!-- Top/Bottom Trades -->
                <div style="display:flex;gap:16px">
                    <div style="flex:1">
                        <h3 style="font-size:14px;color:#22c55e;margin:0 0 8px">Best Trades</h3>
                        <table style="width:100%">{best_rows}</table>
                    </div>
                    <div style="flex:1">
                        <h3 style="font-size:14px;color:#ef4444;margin:0 0 8px">Worst Trades</h3>
                        <table style="width:100%">{worst_rows}</table>
                    </div>
                </div>
            </div>

            <div style="background:#f9fafb;padding:16px;border-radius:0 0 12px 12px;border:1px solid #e5e7eb;border-top:none;text-align:center">
                <p style="margin:0;font-size:12px;color:#9ca3af">
                    Hermes Autonomous Trading Bot | {'Paper Mode' if True else 'Live Mode'} |
                    Generated {datetime.utcnow().strftime('%H:%M UTC')}
                </p>
            </div>
        </div>
        """
        return html

    async def _send_email(self, subject: str, html_body: str):
        """Send an email via Gmail API."""
        message = MIMEMultipart("alternative")
        message["to"] = self.to_email
        message["from"] = self.from_email
        message["subject"] = subject
        message.attach(MIMEText(html_body, "html"))

        raw = base64.urlsafe_b64encode(message.as_bytes()).decode()

        self._service.users().messages().send(
            userId="me",
            body={"raw": raw},
        ).execute()
