"""Tests for the FastAPI API endpoints."""

import pytest
import sqlite3
from datetime import date
from fastapi.testclient import TestClient

from src.api.app import app
from src.persistence.database import init_schema, reset_database


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Create a test client with isolated in-memory database."""
    # Use a unique file per test
    import uuid
    db_path = tmp_path / f"test_{uuid.uuid4().hex}.db"
    
    # Patch get_connection to return a new connection to this test's db
    def mock_get_connection(db_path_arg=None):
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        init_schema(conn)
        return conn
    
    from src.persistence import database
    monkeypatch.setattr(database, "get_connection", mock_get_connection)
    
    with TestClient(app) as c:
        yield c


class TestHealthEndpoints:
    """Test health check endpoints."""

    def test_root(self, client):
        response = client.get("/")
        assert response.status_code == 200
        assert response.json()["status"] == "healthy"

    def test_health(self, client):
        response = client.get("/health")
        assert response.status_code == 200


class TestCreateRun:
    """Test POST /runs endpoint."""

    def test_create_run_basic(self, client):
        response = client.post("/runs", json={
            "start_date": "2024-01-15",
            "end_date": "2024-01-20",
        })
        assert response.status_code == 201
        data = response.json()
        assert data["status"] == "completed"
        assert data["run_id"] is not None

    def test_create_run_with_filters(self, client):
        response = client.post("/runs", json={
            "start_date": "2024-01-15",
            "end_date": "2024-01-20",
            "currencies": ["USD"],
        })
        assert response.status_code == 201
        data = response.json()
        assert data["status"] == "completed"
        assert data["trade_count"] is not None

    def test_create_run_with_approval(self, client):
        response = client.post("/runs", json={
            "start_date": "2024-01-15",
            "end_date": "2024-01-20",
            "require_approval": True,
        })
        assert response.status_code == 201
        data = response.json()
        assert data["status"] == "paused"
        assert data["pending_approval"] is True
        assert data["paused_at_node"] == "await_approval"


class TestListRuns:
    """Test GET /runs endpoint."""

    def test_list_runs_returns_200(self, client):
        response = client.get("/runs")
        assert response.status_code == 200
        assert isinstance(response.json(), list)

    def test_list_runs_includes_created_run(self, client):
        # Create a run first
        create_response = client.post("/runs", json={
            "start_date": "2024-01-15",
            "end_date": "2024-01-20",
        })
        run_id = create_response.json()["run_id"]
        
        response = client.get("/runs")
        assert response.status_code == 200
        runs = response.json()
        run_ids = [r["run_id"] for r in runs]
        assert run_id in run_ids

    def test_list_runs_filter_by_status(self, client):
        # Create paused run
        create_response = client.post("/runs", json={
            "start_date": "2024-01-15",
            "end_date": "2024-01-20",
            "require_approval": True,
        })
        run_id = create_response.json()["run_id"]
        
        # Filter by status
        response = client.get("/runs?status=paused")
        assert response.status_code == 200
        runs = response.json()
        # The created run should be in the paused list
        run_ids = [r["run_id"] for r in runs]
        assert run_id in run_ids
        assert all(r["status"] == "paused" for r in runs)


class TestGetRun:
    """Test GET /runs/{run_id} endpoint."""

    def test_get_run_exists(self, client):
        # Create a run first
        create_response = client.post("/runs", json={
            "start_date": "2024-01-15",
            "end_date": "2024-01-20",
        })
        run_id = create_response.json()["run_id"]
        
        response = client.get(f"/runs/{run_id}")
        assert response.status_code == 200
        assert response.json()["run_id"] == run_id

    def test_get_run_not_found(self, client):
        response = client.get("/runs/nonexistent-id")
        assert response.status_code == 404


class TestApproveRun:
    """Test POST /runs/{run_id}/approve endpoint."""

    def test_approve_paused_run(self, client):
        # Create a paused run
        create_response = client.post("/runs", json={
            "start_date": "2024-01-15",
            "end_date": "2024-01-20",
            "require_approval": True,
        })
        run_id = create_response.json()["run_id"]
        
        # Approve it
        response = client.post(f"/runs/{run_id}/approve", json={
            "approved_by": "test_user",
            "notes": "Looks good",
        })
        assert response.status_code == 200
        data = response.json()
        assert data["pending_approval"] is False
        assert data["approved_by"] == "test_user"
        assert data["status"] == "paused"  # Still paused until resume

    def test_approve_with_edits(self, client):
        # Create a paused run
        create_response = client.post("/runs", json={
            "start_date": "2024-01-15",
            "end_date": "2024-01-20",
            "require_approval": True,
        })
        run_id = create_response.json()["run_id"]
        
        # Approve with edited subject
        response = client.post(f"/runs/{run_id}/approve", json={
            "approved_by": "editor",
            "edited_subject": "Updated Subject Line",
        })
        assert response.status_code == 200

    def test_approve_not_paused(self, client):
        # Create a completed run (not paused)
        create_response = client.post("/runs", json={
            "start_date": "2024-01-15",
            "end_date": "2024-01-20",
        })
        run_id = create_response.json()["run_id"]
        
        # Try to approve
        response = client.post(f"/runs/{run_id}/approve", json={
            "approved_by": "test_user",
        })
        assert response.status_code == 400


class TestResumeRun:
    """Test POST /runs/{run_id}/resume endpoint."""

    def test_resume_approved_run(self, client):
        # Create a paused run
        create_response = client.post("/runs", json={
            "start_date": "2024-01-15",
            "end_date": "2024-01-20",
            "require_approval": True,
        })
        run_id = create_response.json()["run_id"]
        
        # Approve it
        client.post(f"/runs/{run_id}/approve", json={
            "approved_by": "test_user",
        })
        
        # Resume it
        response = client.post(f"/runs/{run_id}/resume", json={})
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "completed"

    def test_resume_without_approval(self, client):
        # Create a paused run
        create_response = client.post("/runs", json={
            "start_date": "2024-01-15",
            "end_date": "2024-01-20",
            "require_approval": True,
        })
        run_id = create_response.json()["run_id"]
        
        # Try to resume without approving
        response = client.post(f"/runs/{run_id}/resume", json={})
        assert response.status_code == 400
        assert "approved" in response.json()["detail"].lower()


class TestGetEvents:
    """Test GET /runs/{run_id}/events endpoint."""

    def test_get_events(self, client):
        # Create a run
        create_response = client.post("/runs", json={
            "start_date": "2024-01-15",
            "end_date": "2024-01-20",
        })
        run_id = create_response.json()["run_id"]
        
        # Get events
        response = client.get(f"/runs/{run_id}/events")
        assert response.status_code == 200
        events = response.json()
        assert len(events) > 0
        
        # Check event structure
        event_types = [e["event_type"] for e in events]
        assert "node_started" in event_types
        assert "node_completed" in event_types


class TestFullHITLWorkflow:
    """Integration test for full human-in-the-loop workflow."""

    def test_complete_hitl_flow(self, client):
        # 1. Create run requiring approval
        create_response = client.post("/runs", json={
            "start_date": "2024-01-15",
            "end_date": "2024-01-20",
            "currencies": ["USD"],
            "require_approval": True,
        })
        assert create_response.status_code == 201
        run_id = create_response.json()["run_id"]
        assert create_response.json()["status"] == "paused"
        
        # 2. Review the run (get details)
        detail_response = client.get(f"/runs/{run_id}")
        assert detail_response.status_code == 200
        assert detail_response.json()["validation_passed"] is True
        
        # 3. Approve with edited subject
        approve_response = client.post(f"/runs/{run_id}/approve", json={
            "approved_by": "senior_trader",
            "notes": "Reviewed and approved for distribution",
            "edited_subject": "APPROVED: Bond Trades Digest",
        })
        assert approve_response.status_code == 200
        assert approve_response.json()["pending_approval"] is False
        
        # 4. Resume the workflow
        resume_response = client.post(f"/runs/{run_id}/resume", json={})
        assert resume_response.status_code == 200
        assert resume_response.json()["status"] == "completed"
        
        # 5. Verify final state
        final_response = client.get(f"/runs/{run_id}")
        assert final_response.status_code == 200
        final_data = final_response.json()
        assert final_data["status"] == "completed"
        assert final_data["approved_by"] == "senior_trader"
        
        # 6. Check event trail
        events_response = client.get(f"/runs/{run_id}/events")
        events = events_response.json()
        event_types = [e["event_type"] for e in events]
        assert "workflow_resumed" in event_types
