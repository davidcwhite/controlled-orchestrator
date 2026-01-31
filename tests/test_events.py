"""Tests for workflow event models."""

import pytest
from datetime import datetime

from src.workflows.events import (
    WorkflowEvent,
    create_workflow_event,
    create_node_event,
)


class TestWorkflowEvent:
    """Tests for the WorkflowEvent model."""

    def test_create_event_with_defaults(self):
        event = WorkflowEvent(
            run_id="test-run-123",
            event_type="workflow_started",
        )
        assert event.event_id is not None
        assert event.run_id == "test-run-123"
        assert event.timestamp is not None
        assert event.payload == {}

    def test_event_with_payload(self):
        event = WorkflowEvent(
            run_id="test-run-123",
            event_type="node_completed",
            node_name="fetch_trades",
            payload={"trade_count": 42},
            duration_ms=150,
        )
        assert event.payload["trade_count"] == 42
        assert event.duration_ms == 150


class TestCreateWorkflowEvent:
    """Tests for the create_workflow_event factory."""

    def test_creates_workflow_level_event(self):
        event = create_workflow_event(
            run_id="run-123",
            event_type="workflow_started",
        )
        assert event.node_name is None
        assert event.event_type == "workflow_started"

    def test_includes_payload(self):
        event = create_workflow_event(
            run_id="run-123",
            event_type="workflow_completed",
            payload={"final_status": "success"},
        )
        assert event.payload["final_status"] == "success"


class TestCreateNodeEvent:
    """Tests for the create_node_event factory."""

    def test_creates_node_event(self):
        event = create_node_event(
            run_id="run-123",
            node_name="fetch_trades",
            event_type="node_started",
        )
        assert event.node_name == "fetch_trades"
        assert event.event_type == "node_started"

    def test_raises_on_empty_node_name(self):
        with pytest.raises(ValueError):
            create_node_event(
                run_id="run-123",
                node_name="",
                event_type="node_started",
            )

    def test_raises_on_invalid_event_type(self):
        """Node events must be node_started, node_completed, or node_failed."""
        with pytest.raises(ValueError):
            create_node_event(
                run_id="run-123",
                node_name="fetch_trades",
                event_type="workflow_started",  # Wrong type for node event
            )

    def test_includes_duration_for_completed(self):
        event = create_node_event(
            run_id="run-123",
            node_name="fetch_trades",
            event_type="node_completed",
            duration_ms=250,
        )
        assert event.duration_ms == 250

    def test_links_parent_event(self):
        start_event = create_node_event(
            run_id="run-123",
            node_name="fetch_trades",
            event_type="node_started",
        )
        end_event = create_node_event(
            run_id="run-123",
            node_name="fetch_trades",
            event_type="node_completed",
            parent_event_id=start_event.event_id,
        )
        assert end_event.parent_event_id == start_event.event_id


# =============================================================================
# YOUR TURN: Add a test for correlation_id
# =============================================================================
#
# Write a test that:
# 1. Creates a node event with a correlation_id
# 2. Verifies the correlation_id is preserved in the event
#
# This tests distributed tracing capability.

class TestCorrelationId:
    """Tests for correlation ID handling."""

    def test_node_event_preserves_correlation_id(self):
        # TODO: Implement this test
        pass
