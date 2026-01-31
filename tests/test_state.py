"""Tests for workflow state models."""

import pytest
from datetime import date
from decimal import Decimal

from src.workflows.state import (
    Trade,
    DigestRequest,
    DigestOutput,
    IntermediateState,
    WorkflowState,
)


class TestTrade:
    """Tests for the Trade model."""

    def test_create_valid_trade(self):
        trade = Trade(
            trade_id="T001",
            trade_date=date(2024, 1, 15),
            ticker="AAPL",
            currency="USD",
            issuer="Apple Inc",
            notional=Decimal("1000000"),
            side="BUY",
        )
        assert trade.trade_id == "T001"
        assert trade.notional == Decimal("1000000")
        assert trade.side == "BUY"

    def test_trade_side_validation(self):
        """Side must be BUY or SELL."""
        with pytest.raises(ValueError):
            Trade(
                trade_id="T001",
                trade_date=date(2024, 1, 15),
                ticker="AAPL",
                currency="USD",
                issuer="Apple Inc",
                notional=Decimal("1000000"),
                side="INVALID",  # Should fail
            )


class TestDigestRequest:
    """Tests for the DigestRequest model."""

    def test_create_minimal_request(self):
        """Request with only required fields."""
        request = DigestRequest(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
        )
        assert request.tickers is None
        assert request.currencies is None
        assert request.issuers is None

    def test_create_request_with_filters(self):
        """Request with all filters specified."""
        request = DigestRequest(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
            tickers=["AAPL", "MSFT"],
            currencies=["USD"],
            issuers=["Apple Inc"],
        )
        assert request.tickers == ["AAPL", "MSFT"]
        assert len(request.currencies) == 1


class TestWorkflowState:
    """Tests for the WorkflowState model."""

    def test_create_with_defaults(self):
        """State should have sensible defaults."""
        state = WorkflowState()
        assert state.run_id is not None
        assert len(state.run_id) == 36  # UUID length
        assert state.status == "pending"
        assert state.input is None
        assert state.output is None
        assert state.intermediate is not None

    def test_create_with_input(self):
        """State with input request."""
        request = DigestRequest(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
        )
        state = WorkflowState(status="running", input=request)
        assert state.status == "running"
        assert state.input.start_date == date(2024, 1, 1)

    def test_status_validation(self):
        """Status must be a valid enum value."""
        with pytest.raises(ValueError):
            WorkflowState(status="invalid_status")

    def test_state_serialization(self):
        """State should serialize to JSON cleanly."""
        state = WorkflowState(
            status="running",
            input=DigestRequest(
                start_date=date(2024, 1, 1),
                end_date=date(2024, 1, 31),
            ),
        )
        json_str = state.model_dump_json()
        assert "running" in json_str
        assert "2024-01-01" in json_str


# =============================================================================
# YOUR TURN: Add a test for IntermediateState
# =============================================================================
# 
# Write a test that:
# 1. Creates an IntermediateState with some trades in raw_trades
# 2. Verifies the default values for filtered_trades, aggregations, etc.
# 3. Verifies validation_passed defaults to False
#
# Hint: Look at TestWorkflowState.test_create_with_defaults for the pattern

class TestIntermediateState:
    """Tests for the IntermediateState model."""

    def test_default_values(self):
        # TODO: Implement this test
        pass
