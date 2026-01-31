"""Tests for observability components."""

import pytest
from datetime import datetime, timezone
import json

from src.observability.logging import (
    StructuredFormatter,
    get_logger,
    configure_logging,
    set_context,
    clear_context,
    log_node_start,
    log_node_complete,
)
from src.observability.metrics import (
    Counter,
    Histogram,
    MetricsRegistry,
    Timer,
    metrics,
)
from src.observability.tracing import (
    build_trace_view,
    format_trace_timeline,
    TraceView,
)
from src.workflows.events import WorkflowEvent


class TestStructuredLogging:
    """Tests for structured logging."""

    def test_structured_formatter_basic(self):
        formatter = StructuredFormatter()
        
        class MockRecord:
            levelname = "INFO"
            name = "test.logger"
            exc_info = None
            
            def getMessage(self):
                return "Test message"
        
        record = MockRecord()
        output = formatter.format(record)
        data = json.loads(output)
        
        assert data["level"] == "INFO"
        assert data["logger"] == "test.logger"
        assert data["message"] == "Test message"
        assert "timestamp" in data

    def test_context_vars(self):
        clear_context()
        set_context(run_id="test-run", node_name="test-node")
        
        # Context should be set (tested indirectly through logger)
        # Clear to avoid affecting other tests
        clear_context()

    def test_get_logger(self):
        logger = get_logger("test")
        assert logger is not None


class TestCounter:
    """Tests for Counter metric."""

    def test_counter_initial_value(self):
        counter = Counter("test", "Test counter")
        assert counter.get() == 0

    def test_counter_increment(self):
        counter = Counter("test", "Test counter")
        counter.inc()
        assert counter.get() == 1

    def test_counter_increment_by_amount(self):
        counter = Counter("test", "Test counter")
        counter.inc(5)
        assert counter.get() == 5

    def test_counter_multiple_increments(self):
        counter = Counter("test", "Test counter")
        counter.inc(3)
        counter.inc(2)
        assert counter.get() == 5


class TestHistogram:
    """Tests for Histogram metric."""

    def test_histogram_initial_state(self):
        hist = Histogram("test", "Test histogram")
        stats = hist.get_stats()
        assert stats["count"] == 0
        assert stats["sum"] == 0
        assert stats["avg"] == 0

    def test_histogram_single_observation(self):
        hist = Histogram("test", "Test histogram")
        hist.observe(100)
        stats = hist.get_stats()
        assert stats["count"] == 1
        assert stats["sum"] == 100
        assert stats["avg"] == 100
        assert stats["min"] == 100
        assert stats["max"] == 100

    def test_histogram_multiple_observations(self):
        hist = Histogram("test", "Test histogram")
        hist.observe(100)
        hist.observe(200)
        hist.observe(300)
        stats = hist.get_stats()
        assert stats["count"] == 3
        assert stats["sum"] == 600
        assert stats["avg"] == 200
        assert stats["min"] == 100
        assert stats["max"] == 300


class TestTimer:
    """Tests for Timer context manager."""

    def test_timer_measures_time(self):
        import time
        with Timer() as t:
            time.sleep(0.01)  # 10ms
        
        # Should be at least 10ms
        assert t.elapsed_ms >= 10

    def test_timer_zero_before_exit(self):
        t = Timer()
        assert t.elapsed_ms == 0


class TestMetricsRegistry:
    """Tests for MetricsRegistry singleton."""

    def test_registry_is_singleton(self):
        r1 = MetricsRegistry()
        r2 = MetricsRegistry()
        assert r1 is r2

    def test_registry_has_counters(self):
        registry = MetricsRegistry()
        assert hasattr(registry, "workflow_runs_total")
        assert hasattr(registry, "workflow_runs_completed")
        assert hasattr(registry, "node_executions_total")

    def test_registry_has_histograms(self):
        registry = MetricsRegistry()
        assert hasattr(registry, "workflow_duration_ms")
        assert hasattr(registry, "node_duration_ms")

    def test_get_all_metrics(self):
        registry = MetricsRegistry()
        all_metrics = registry.get_all_metrics()
        
        assert "counters" in all_metrics
        assert "histograms" in all_metrics
        assert "collected_at" in all_metrics

    def test_get_node_histogram(self):
        registry = MetricsRegistry()
        hist = registry.get_node_histogram("test_node")
        assert hist is not None
        
        # Same node should return same histogram
        hist2 = registry.get_node_histogram("test_node")
        assert hist is hist2


class TestTracing:
    """Tests for trace view building."""

    def test_build_trace_view_empty(self):
        trace = build_trace_view("test-run", [])
        assert trace.run_id == "test-run"
        assert trace.status == "unknown"
        assert trace.event_count == 0

    def test_build_trace_view_with_events(self):
        events = [
            WorkflowEvent(
                run_id="test-run",
                event_type="workflow_started",
                timestamp=datetime(2024, 1, 15, 10, 0, 0, tzinfo=timezone.utc),
            ),
            WorkflowEvent(
                run_id="test-run",
                event_type="node_started",
                node_name="validate_input",
                timestamp=datetime(2024, 1, 15, 10, 0, 0, 1000, tzinfo=timezone.utc),
            ),
            WorkflowEvent(
                run_id="test-run",
                event_type="node_completed",
                node_name="validate_input",
                duration_ms=5,
                timestamp=datetime(2024, 1, 15, 10, 0, 0, 6000, tzinfo=timezone.utc),
            ),
            WorkflowEvent(
                run_id="test-run",
                event_type="workflow_completed",
                timestamp=datetime(2024, 1, 15, 10, 0, 1, tzinfo=timezone.utc),
            ),
        ]
        
        trace = build_trace_view("test-run", events)
        
        assert trace.run_id == "test-run"
        assert trace.status == "completed"
        assert trace.event_count == 4
        assert len(trace.spans) == 4
        assert "validate_input" in trace.node_summary

    def test_build_trace_view_with_errors(self):
        events = [
            WorkflowEvent(
                run_id="test-run",
                event_type="workflow_started",
                timestamp=datetime(2024, 1, 15, 10, 0, 0, tzinfo=timezone.utc),
            ),
            WorkflowEvent(
                run_id="test-run",
                event_type="node_failed",
                node_name="validate_input",
                timestamp=datetime(2024, 1, 15, 10, 0, 0, 5000, tzinfo=timezone.utc),
            ),
            WorkflowEvent(
                run_id="test-run",
                event_type="workflow_failed",
                timestamp=datetime(2024, 1, 15, 10, 0, 1, tzinfo=timezone.utc),
            ),
        ]
        
        trace = build_trace_view("test-run", events)
        
        assert trace.status == "failed"
        assert trace.error_count == 1

    def test_format_trace_timeline(self):
        events = [
            WorkflowEvent(
                run_id="test-run",
                event_type="workflow_started",
                timestamp=datetime(2024, 1, 15, 10, 0, 0, tzinfo=timezone.utc),
            ),
            WorkflowEvent(
                run_id="test-run",
                event_type="node_completed",
                node_name="validate_input",
                duration_ms=5,
                timestamp=datetime(2024, 1, 15, 10, 0, 0, 5000, tzinfo=timezone.utc),
            ),
        ]
        
        trace = build_trace_view("test-run", events)
        timeline = format_trace_timeline(trace)
        
        assert "test-run" in timeline
        assert "validate_input" in timeline

    def test_trace_node_summary_stats(self):
        events = [
            WorkflowEvent(
                run_id="test-run",
                event_type="node_completed",
                node_name="test_node",
                duration_ms=10,
                timestamp=datetime(2024, 1, 15, 10, 0, 0, tzinfo=timezone.utc),
            ),
            WorkflowEvent(
                run_id="test-run",
                event_type="node_completed",
                node_name="test_node",
                duration_ms=20,
                timestamp=datetime(2024, 1, 15, 10, 0, 1, tzinfo=timezone.utc),
            ),
            WorkflowEvent(
                run_id="test-run",
                event_type="node_completed",
                node_name="test_node",
                duration_ms=30,
                timestamp=datetime(2024, 1, 15, 10, 0, 2, tzinfo=timezone.utc),
            ),
        ]
        
        trace = build_trace_view("test-run", events)
        summary = trace.node_summary["test_node"]
        
        assert summary["count"] == 3
        assert summary["total_ms"] == 60
        assert summary["avg_ms"] == 20
        assert summary["min_ms"] == 10
        assert summary["max_ms"] == 30


class TestAPIObservabilityEndpoints:
    """Tests for API observability endpoints."""

    @pytest.fixture
    def client(self, tmp_path, monkeypatch):
        """Create a test client with isolated database."""
        import sqlite3
        import uuid
        from fastapi.testclient import TestClient
        from src.api.app import app
        from src.persistence.database import init_schema
        
        db_path = tmp_path / f"test_{uuid.uuid4().hex}.db"
        
        def mock_get_connection(db_path_arg=None):
            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
            init_schema(conn)
            return conn
        
        from src.persistence import database
        monkeypatch.setattr(database, "get_connection", mock_get_connection)
        
        with TestClient(app) as c:
            yield c

    def test_metrics_endpoint(self, client):
        response = client.get("/metrics")
        assert response.status_code == 200
        data = response.json()
        assert "counters" in data
        assert "histograms" in data

    def test_trace_endpoint(self, client):
        # Create a run
        create_response = client.post("/runs", json={
            "start_date": "2024-01-15",
            "end_date": "2024-01-20",
        })
        run_id = create_response.json()["run_id"]
        
        # Get trace
        response = client.get(f"/runs/{run_id}/trace")
        assert response.status_code == 200
        data = response.json()
        
        assert data["run_id"] == run_id
        assert "spans" in data
        assert "node_summary" in data
        assert data["event_count"] > 0

    def test_trace_endpoint_not_found(self, client):
        response = client.get("/runs/nonexistent/trace")
        assert response.status_code == 404
