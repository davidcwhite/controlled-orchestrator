"""
Trade API adapter.

This module provides access to trade data. In production, this would call
an external API. For testing and development, it loads from fixtures.
"""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Optional

from src.workflows.state import Trade


# Path to fixtures (relative to project root)
FIXTURES_PATH = Path(__file__).parent.parent.parent / "fixtures" / "trades.json"


class TradeAPIClient:
    """
    Client for fetching trade data.
    
    Supports two modes:
    - fixture_mode=True: Load from fixtures/trades.json (deterministic)
    - fixture_mode=False: Call external API (not implemented yet)
    """
    
    def __init__(self, fixture_mode: bool = True):
        self.fixture_mode = fixture_mode
        self._fixture_data: Optional[list[Trade]] = None
    
    def _load_fixtures(self) -> list[Trade]:
        """Load and cache fixture data."""
        if self._fixture_data is not None:
            return self._fixture_data
        
        with open(FIXTURES_PATH) as f:
            data = json.load(f)
        
        self._fixture_data = [
            Trade(
                trade_id=t["trade_id"],
                trade_date=date.fromisoformat(t["trade_date"]),
                ticker=t["ticker"],
                currency=t["currency"],
                issuer=t["issuer"],
                notional=Decimal(t["notional"]),
                side=t["side"],
            )
            for t in data["trades"]
        ]
        return self._fixture_data
    
    def fetch_trades(
        self,
        start_date: date,
        end_date: date,
    ) -> list[Trade]:
        """
        Fetch trades within the given date range.
        
        Args:
            start_date: Inclusive start date
            end_date: Inclusive end date
            
        Returns:
            List of trades within the date range
        """
        if self.fixture_mode:
            all_trades = self._load_fixtures()
            return [
                t for t in all_trades
                if start_date <= t.trade_date <= end_date
            ]
        else:
            # TODO: Implement real API call
            raise NotImplementedError("Real API not implemented yet")


# =============================================================================
# YOUR TURN: Add a method to fetch trades with filtering
# =============================================================================
#
# Add a method `fetch_trades_filtered` that:
# 1. Calls fetch_trades to get trades in date range
# 2. Applies optional filters for tickers, currencies, issuers
# 3. Returns the filtered list
#
# Signature:
#   def fetch_trades_filtered(
#       self,
#       start_date: date,
#       end_date: date,
#       tickers: Optional[list[str]] = None,
#       currencies: Optional[list[str]] = None,
#       issuers: Optional[list[str]] = None,
#   ) -> list[Trade]:
#
# Hint: If a filter is None, don't filter on that field.
# Example: if tickers=["AAPL"], only return trades where ticker == "AAPL"
    def fetch_trades_filtered(
        self,
        start_date: date,
        end_date: date,
        tickers: Optional[list[str]] = None,
        currencies: Optional[list[str]] = None,
        issuers: Optional[list[str]] = None,
    ) -> list[Trade]:
        """
        Fetch trades within the given date range and apply optional filters.
        
        Args:
            start_date: Inclusive start date
            end_date: Inclusive end date
            tickers: Optional list of tickers to filter by
            currencies: Optional list of currencies to filter by
            issuers: Optional list of issuers to filter by
            
        Returns:
            List of trades within the date range and filters
        """
        trades = self.fetch_trades(start_date, end_date)
        if tickers:
            trades = [t for t in trades if t.ticker in tickers]
        if currencies:
            trades = [t for t in trades if t.currency in currencies]
        if issuers:
            trades = [t for t in trades if t.issuer in issuers]
        return trades

# =============================================================================
# EXAMPLE USAGE
# =============================================================================
if __name__ == "__main__":
    client = TradeAPIClient(fixture_mode=True)
    trades = client.fetch_trades(
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 31),
    )
    print(f"Fetched {len(trades)} trades")
    for t in trades[:3]:
        print(f"  {t.trade_id}: {t.ticker} {t.side} {t.notional} {t.currency}")
