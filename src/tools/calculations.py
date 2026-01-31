"""
Deterministic calculation tools.

These functions are PURE — same input always produces same output.
No side effects, no external calls, no randomness.

This isolation enables:
1. Unit testing with exact assertions
2. Replay verification
3. Clear audit trail
"""

from decimal import Decimal
from typing import Optional
from collections import defaultdict

from src.workflows.state import Trade


def calculate_total_notional(trades: list[Trade]) -> Decimal:
    """
    Calculate sum of notional values.
    
    Args:
        trades: List of trades
        
    Returns:
        Total notional as Decimal
    """
    return sum(t.notional for t in trades) if trades else Decimal(0)


def calculate_net_notional(trades: list[Trade]) -> Decimal:
    """
    Calculate net notional (buys - sells).
    
    Args:
        trades: List of trades
        
    Returns:
        Net notional (positive = net buy, negative = net sell)
    """
    total = Decimal(0)
    for t in trades:
        if t.side == "BUY":
            total += t.notional
        else:
            total -= t.notional
    return total


def aggregate_by_field(
    trades: list[Trade],
    field: str,
) -> dict[str, Decimal]:
    """
    Aggregate notional by a trade field.
    
    Args:
        trades: List of trades
        field: Field name to group by (ticker, currency, issuer, side)
        
    Returns:
        Dict mapping field values to total notional
        
    Raises:
        ValueError: If field is not a valid trade attribute
    """
    valid_fields = {"ticker", "currency", "issuer", "side"}
    if field not in valid_fields:
        raise ValueError(f"Invalid field '{field}'. Must be one of: {valid_fields}")
    
    result: dict[str, Decimal] = defaultdict(Decimal)
    for t in trades:
        key = getattr(t, field)
        result[key] += t.notional
    
    return dict(result)


def calculate_trade_summary(trades: list[Trade]) -> dict:
    """
    Calculate comprehensive trade summary statistics.
    
    Args:
        trades: List of trades
        
    Returns:
        Dict with summary statistics
    """
    if not trades:
        return {
            "trade_count": 0,
            "total_notional": Decimal(0),
            "net_notional": Decimal(0),
            "buy_count": 0,
            "sell_count": 0,
            "unique_tickers": 0,
            "unique_currencies": 0,
            "unique_issuers": 0,
        }
    
    buy_trades = [t for t in trades if t.side == "BUY"]
    sell_trades = [t for t in trades if t.side == "SELL"]
    
    return {
        "trade_count": len(trades),
        "total_notional": calculate_total_notional(trades),
        "net_notional": calculate_net_notional(trades),
        "buy_count": len(buy_trades),
        "sell_count": len(sell_trades),
        "buy_notional": calculate_total_notional(buy_trades),
        "sell_notional": calculate_total_notional(sell_trades),
        "unique_tickers": len({t.ticker for t in trades}),
        "unique_currencies": len({t.currency for t in trades}),
        "unique_issuers": len({t.issuer for t in trades}),
    }


def filter_trades(
    trades: list[Trade],
    tickers: Optional[list[str]] = None,
    currencies: Optional[list[str]] = None,
    issuers: Optional[list[str]] = None,
    sides: Optional[list[str]] = None,
    min_notional: Optional[Decimal] = None,
    max_notional: Optional[Decimal] = None,
) -> list[Trade]:
    """
    Filter trades by multiple criteria.
    
    All filters are optional. If None, no filtering on that field.
    Multiple filters are ANDed together.
    
    Args:
        trades: List of trades to filter
        tickers: Include only these tickers
        currencies: Include only these currencies
        issuers: Include only these issuers
        sides: Include only these sides ("BUY", "SELL")
        min_notional: Minimum notional (inclusive)
        max_notional: Maximum notional (inclusive)
        
    Returns:
        Filtered list of trades
    """
    result = trades
    
    if tickers:
        result = [t for t in result if t.ticker in tickers]
    if currencies:
        result = [t for t in result if t.currency in currencies]
    if issuers:
        result = [t for t in result if t.issuer in issuers]
    if sides:
        result = [t for t in result if t.side in sides]
    if min_notional is not None:
        result = [t for t in result if t.notional >= min_notional]
    if max_notional is not None:
        result = [t for t in result if t.notional <= max_notional]
    
    return result


def sort_trades(
    trades: list[Trade],
    by: str = "trade_date",
    descending: bool = False,
) -> list[Trade]:
    """
    Sort trades by a field.
    
    Args:
        trades: List of trades
        by: Field to sort by (trade_date, notional, ticker, currency)
        descending: If True, sort in descending order
        
    Returns:
        Sorted list of trades (new list, does not modify input)
    """
    valid_fields = {"trade_date", "notional", "ticker", "currency", "issuer"}
    if by not in valid_fields:
        raise ValueError(f"Invalid sort field '{by}'. Must be one of: {valid_fields}")
    
    return sorted(trades, key=lambda t: getattr(t, by), reverse=descending)
