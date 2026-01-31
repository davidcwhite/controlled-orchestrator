"""Tests for persistence layer."""

import pytest
import sqlite3
from datetime import date, datetime
from decimal import Decimal

from src.workflows.state import (
    WorkflowState,
    DigestRequest,
    DigestOutput,
    IntermediateState,
    Trade,
)
from src.workflows.events import WorkflowEvent, create_node_event
from src.persistence.database import get_connection, init_schema, reset_database
from src.persistence.repository import WorkflowRepository
from src.persistence.event_store import SQLiteEventStore


@pytest.fixture
def test_db():
    """Create an in-memory database for testing."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    init_schema(conn)
    yield conn
    conn.close()


@pytest.fixture
def repository(test_db):
    """Create a repository with test database."""
    return WorkflowRepository(conn=test_db)


@pytest.fixture
def event_store(test_db):
    """Create an event store with test database."""
    return SQLiteEventStore(conn=test_db)


class TestDatabase:
    """Tests for database setup."""

    def test_schema_creates_tables(self, test_db):
        cursor = test_db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        tables = [row[0] for row in cursor.fetchall()]
        assert "workflow_runs" in tables
        assert "workflow_events" in tables

    def test_reset_database(self, test_db):
        # Insert some data
        test_db.execute(
            "INSERT INTO workflow_runs (run_id, status, input_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            ("test", "pending", "{}", "2024-01-01", "2024-01-01")
        )
        test_db.commit()
        
        # Reset
        reset_database(test_db)
        
        # Verify empty
        cursor = test_db.execute("SELECT COUNT(*) FROM workflow_runs")
        assert cursor.fetchone()[0] == 0


class TestWorkflowRepository:
    """Tests for WorkflowRepository."""

    def test_save_and_get(self, repository):
        state = WorkflowState(
            status="running",
            input=DigestRequest(
                start_date=date(2024, 1, 1),
                end_date=date(2024, 1, 31),
            ),
        )
        
        repository.save(state)
        loaded = repository.get(state.run_id)
        
        assert loaded is not None
        assert loaded.run_id == state.run_id
        assert loaded.status == "running"
        assert loaded.input.start_date == date(2024, 1, 1)

    def test_get_nonexistent_returns_none(self, repository):
        result = repository.get("nonexistent-id")
        assert result is None

    def test_update_existing(self, repository):
        state = WorkflowState(status="pending")
        repository.save(state)
        
        # Update status
        state.status = "completed"
        repository.save(state)
        
        loaded = repository.get(state.run_id)
        assert loaded.status == "completed"

    def test_list_runs(self, repository):
        # Create multiple runs
        for status in ["pending", "running", "completed"]:
            state = WorkflowState(status=status)
            repository.save(state)
        
        all_runs = repository.list_runs()
        assert len(all_runs) == 3

    def test_list_runs_filter_by_status(self, repository):
        repository.save(WorkflowState(status="completed"))
        repository.save(WorkflowState(status="completed"))
        repository.save(WorkflowState(status="failed"))
        
        completed = repository.list_runs(status="completed")
        assert len(completed) == 2

    def test_delete(self, repository):
        state = WorkflowState(status="pending")
        repository.save(state)
        
        deleted = repository.delete(state.run_id)
        assert deleted is True
        
        loaded = repository.get(state.run_id)
        assert loaded is None

    def test_delete_nonexistent(self, repository):
        deleted = repository.delete("nonexistent-id")
        assert deleted is False


class TestEventStore:
    """Tests for SQLiteEventStore."""

    def test_append_and_retrieve(self, event_store):
        event = create_node_event(
            run_id="run-123",
            node_name="validate_input",
            event_type="node_started",
        )
        
        event_store.append(event)
        events = event_store.get_events_for_run("run-123")
        
        assert len(events) == 1
        assert events[0].event_id == event.event_id
        assert events[0].node_name == "validate_input"

    def test_append_batch(self, event_store):
        events = [
            create_node_event("run-123", "validate_input", "node_started"),
            create_node_event("run-123", "validate_input", "node_completed"),
            create_node_event("run-123", "fetch_trades", "node_started"),
        ]
        
        event_store.append_batch(events)
        loaded = event_store.get_events_for_run("run-123")
        
        assert len(loaded) == 3

    def test_events_ordered_by_timestamp(self, event_store):
        # Create events with explicit timestamps
        e1 = WorkflowEvent(
            run_id="run-123",
            event_type="node_started",
            node_name="first",
            timestamp=datetime(2024, 1, 1, 10, 0, 0),
        )
        e2 = WorkflowEvent(
            run_id="run-123",
            event_type="node_started",
            node_name="second",
            timestamp=datetime(2024, 1, 1, 10, 1, 0),
        )
        
        # Insert in reverse order
        event_store.append(e2)
        event_store.append(e1)
        
        loaded = event_store.get_events_for_run("run-123")
        assert loaded[0].node_name == "first"
        assert loaded[1].node_name == "second"

    def test_get_events_by_type(self, event_store):
        events = [
            create_node_event("run-123", "node1", "node_started"),
            create_node_event("run-123", "node1", "node_completed"),
            create_node_event("run-123", "node2", "node_started"),
            create_node_event("run-123", "node2", "node_completed"),
        ]
        event_store.append_batch(events)
        
        completed = event_store.get_events_by_type("run-123", "node_completed")
        assert len(completed) == 2

    def test_get_event_count(self, event_store):
        events = [
            create_node_event("run-123", "node1", "node_started"),
            create_node_event("run-123", "node1", "node_completed"),
        ]
        event_store.append_batch(events)
        
        count = event_store.get_event_count("run-123")
        assert count == 2


# =============================================================================
# YOUR TURN: Add a test for replay
# =============================================================================
#
# Write a test that:
# 1. Runs a workflow and saves state + events
# 2. Replays the workflow
# 3. Verifies deterministic_match is True
#
# This tests that replay correctly identifies deterministic outputs.

class TestReplay:
    """Tests for replay functionality."""

    def test_replay_produces_deterministic_match(self, repository, event_store):
        # TODO: Implement this test
        pass
