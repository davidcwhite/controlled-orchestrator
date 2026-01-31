"""Tests for the digest workflow."""

import pytest
from datetime import date
from decimal import Decimal

from src.workflows.state import DigestRequest, WorkflowState
from src.workflows.digest_workflow import (
    run_digest_workflow,
    build_digest_workflow,
    GraphState,
    validate_input,
    fetch_trades,
    filter_aggregate,
)


class TestValidateInput:
    """Tests for the validate_input node."""

    def test_valid_date_range(self):
        """Valid date range should pass."""
        ws = WorkflowState(
            input=DigestRequest(
                start_date=date(2024, 1, 1),
                end_date=date(2024, 1, 31),
            )
        )
        state: GraphState = {"workflow_state": ws, "events": []}
        
        result = validate_input(state)
        
        assert result["workflow_state"].status == "running"
        assert result["workflow_state"].error_message is None

    def test_invalid_date_range(self):
        """start_date > end_date should fail."""
        ws = WorkflowState(
            input=DigestRequest(
                start_date=date(2024, 1, 31),
                end_date=date(2024, 1, 1),  # Before start
            )
        )
        state: GraphState = {"workflow_state": ws, "events": []}
        
        result = validate_input(state)
        
        assert result["workflow_state"].status == "failed"
        assert "start_date must be <= end_date" in result["workflow_state"].error_message

    def test_missing_input(self):
        """Missing input should fail."""
        ws = WorkflowState(input=None)
        state: GraphState = {"workflow_state": ws, "events": []}
        
        result = validate_input(state)
        
        assert result["workflow_state"].status == "failed"


class TestFetchTrades:
    """Tests for the fetch_trades node."""

    def test_fetches_trades_in_range(self):
        """Should fetch trades within date range."""
        ws = WorkflowState(
            status="running",
            input=DigestRequest(
                start_date=date(2024, 1, 15),
                end_date=date(2024, 1, 20),
            )
        )
        state: GraphState = {"workflow_state": ws, "events": []}
        
        result = fetch_trades(state)
        
        trades = result["workflow_state"].intermediate.raw_trades
        assert len(trades) > 0
        for t in trades:
            assert date(2024, 1, 15) <= t.trade_date <= date(2024, 1, 20)

    def test_emits_events(self):
        """Should emit start and complete events."""
        ws = WorkflowState(
            status="running",
            input=DigestRequest(
                start_date=date(2024, 1, 15),
                end_date=date(2024, 1, 20),
            )
        )
        state: GraphState = {"workflow_state": ws, "events": []}
        
        result = fetch_trades(state)
        
        events = result["events"]
        assert len(events) == 2
        assert events[0].event_type == "node_started"
        assert events[1].event_type == "node_completed"
        assert events[1].payload["trade_count"] > 0


class TestFilterAggregate:
    """Tests for the filter_aggregate node."""

    def test_filters_by_currency(self):
        """Should filter trades by currency."""
        # First fetch trades
        ws = WorkflowState(
            status="running",
            input=DigestRequest(
                start_date=date(2024, 1, 1),
                end_date=date(2024, 1, 31),
                currencies=["USD"],
            )
        )
        state: GraphState = {"workflow_state": ws, "events": []}
        state = fetch_trades(state)
        
        # Then filter
        result = filter_aggregate(state)
        
        filtered = result["workflow_state"].intermediate.filtered_trades
        assert all(t.currency == "USD" for t in filtered)

    def test_computes_aggregations(self):
        """Should compute aggregations by currency, issuer, side."""
        ws = WorkflowState(
            status="running",
            input=DigestRequest(
                start_date=date(2024, 1, 1),
                end_date=date(2024, 1, 31),
            )
        )
        state: GraphState = {"workflow_state": ws, "events": []}
        state = fetch_trades(state)
        result = filter_aggregate(state)
        
        aggs = result["workflow_state"].intermediate.aggregations
        assert "by_currency" in aggs
        assert "by_issuer" in aggs
        assert "by_side" in aggs


class TestWorkflowIntegration:
    """Integration tests for the full workflow."""

    def test_workflow_graph_builds(self):
        """Workflow graph should compile without errors."""
        workflow = build_digest_workflow()
        app = workflow.compile()
        assert app is not None

    # TODO: Add test for successful end-to-end run after draft_digest is implemented
    
    def test_workflow_emits_events_for_each_node(self):
        """Each node should emit at least start/complete events."""
        request = DigestRequest(
            start_date=date(2024, 1, 15),
            end_date=date(2024, 1, 20),
        )
        
        final_state, events = run_digest_workflow(request)
        
        # Should have events from multiple nodes
        node_names = {e.node_name for e in events if e.node_name}
        assert "validate_input" in node_names
        assert "fetch_trades" in node_names
        assert "filter_aggregate" in node_names


# =============================================================================
# YOUR TURN: Add a test for the draft_digest node
# =============================================================================
#
# After you implement draft_digest, write a test that:
# 1. Sets up state with filtered_trades
# 2. Calls draft_digest
# 3. Verifies a DigestOutput was created with correct trade_count
# 4. Verifies total_notional matches sum of filtered trades

class TestDraftDigest:
    """Tests for the draft_digest node."""

    def test_creates_digest_output(self):
        # TODO: Implement after draft_digest is complete
        pass
