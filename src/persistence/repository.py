"""
Workflow run repository.

Handles persistence of WorkflowState to SQLite.
Supports save, load, update, and listing operations.
"""

import json
import sqlite3
from datetime import datetime
from decimal import Decimal
from typing import Optional

from src.workflows.state import (
    WorkflowState,
    DigestRequest,
    DigestOutput,
    IntermediateState,
    Trade,
)
from src.persistence.database import get_connection, init_schema


class DecimalEncoder(json.JSONEncoder):
    """JSON encoder that handles Decimal types."""
    def default(self, obj):
        if isinstance(Decimal, type(obj)):
            return str(obj)
        return super().default(obj)


def _serialize_state(state: WorkflowState) -> dict:
    """Convert WorkflowState to JSON-serializable dict."""
    return json.loads(state.model_dump_json())


def _deserialize_state(row: sqlite3.Row) -> WorkflowState:
    """Reconstruct WorkflowState from database row."""
    input_data = json.loads(row["input_json"]) if row["input_json"] else None
    intermediate_data = json.loads(row["intermediate_json"]) if row["intermediate_json"] else {}
    output_data = json.loads(row["output_json"]) if row["output_json"] else None
    
    return WorkflowState(
        run_id=row["run_id"],
        status=row["status"],
        current_node=row["current_node"],
        input=DigestRequest(**input_data) if input_data else None,
        intermediate=IntermediateState(**intermediate_data) if intermediate_data else IntermediateState(),
        output=DigestOutput(**output_data) if output_data else None,
        error_message=row["error_message"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        # HITL fields
        paused_at_node=row["paused_at_node"] if "paused_at_node" in row.keys() else None,
        pending_approval=bool(row["pending_approval"]) if "pending_approval" in row.keys() else False,
        approval_requested_at=datetime.fromisoformat(row["approval_requested_at"]) if (
            "approval_requested_at" in row.keys() and row["approval_requested_at"]
        ) else None,
        approved_by=row["approved_by"] if "approved_by" in row.keys() else None,
        approved_at=datetime.fromisoformat(row["approved_at"]) if (
            "approved_at" in row.keys() and row["approved_at"]
        ) else None,
        approval_notes=row["approval_notes"] if "approval_notes" in row.keys() else None,
    )


class WorkflowRepository:
    """
    Repository for workflow run persistence.
    
    Provides CRUD operations for WorkflowState.
    """
    
    def __init__(self, conn: Optional[sqlite3.Connection] = None):
        """
        Initialize repository.
        
        Args:
            conn: Database connection. If None, creates new connection.
        """
        self.conn = conn or get_connection()
        init_schema(self.conn)
    
    def save(self, state: WorkflowState) -> None:
        """
        Save or update a workflow run.
        
        Uses INSERT OR REPLACE for upsert behavior.
        """
        data = _serialize_state(state)
        
        self.conn.execute("""
            INSERT OR REPLACE INTO workflow_runs (
                run_id, status, current_node,
                input_json, intermediate_json, output_json,
                error_message, created_at, updated_at,
                paused_at_node, pending_approval, approval_requested_at,
                approved_by, approved_at, approval_notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            state.run_id,
            state.status,
            state.current_node,
            json.dumps(data.get("input")),
            json.dumps(data.get("intermediate")),
            json.dumps(data.get("output")),
            state.error_message,
            state.created_at.isoformat(),
            state.updated_at.isoformat(),
            state.paused_at_node,
            1 if state.pending_approval else 0,
            state.approval_requested_at.isoformat() if state.approval_requested_at else None,
            state.approved_by,
            state.approved_at.isoformat() if state.approved_at else None,
            state.approval_notes,
        ))
        self.conn.commit()
    
    def get(self, run_id: str) -> Optional[WorkflowState]:
        """
        Load a workflow run by ID.
        
        Returns None if not found.
        """
        cursor = self.conn.execute(
            "SELECT * FROM workflow_runs WHERE run_id = ?",
            (run_id,)
        )
        row = cursor.fetchone()
        
        if row is None:
            return None
        
        return _deserialize_state(row)
    
    def list_runs(
        self,
        status: Optional[str] = None,
        limit: int = 100,
    ) -> list[WorkflowState]:
        """
        List workflow runs, optionally filtered by status.
        
        Args:
            status: Filter by status (e.g., "completed", "failed")
            limit: Maximum number of runs to return
            
        Returns:
            List of WorkflowState objects, newest first.
        """
        if status:
            cursor = self.conn.execute(
                """SELECT * FROM workflow_runs 
                   WHERE status = ? 
                   ORDER BY created_at DESC LIMIT ?""",
                (status, limit)
            )
        else:
            cursor = self.conn.execute(
                """SELECT * FROM workflow_runs 
                   ORDER BY created_at DESC LIMIT ?""",
                (limit,)
            )
        
        return [_deserialize_state(row) for row in cursor.fetchall()]
    
    def delete(self, run_id: str) -> bool:
        """
        Delete a workflow run.
        
        Returns True if a run was deleted, False if not found.
        """
        cursor = self.conn.execute(
            "DELETE FROM workflow_runs WHERE run_id = ?",
            (run_id,)
        )
        self.conn.commit()
        return cursor.rowcount > 0


# =============================================================================
# YOUR TURN: Implement get_runs_by_date_range
# =============================================================================
#
# Add a method to WorkflowRepository that:
# 1. Takes start_date and end_date parameters
# 2. Returns all runs where created_at is within that range
# 3. Orders by created_at descending
#
# Signature:
#   def get_runs_by_date_range(
#       self,
#       start_date: datetime,
#       end_date: datetime,
#   ) -> list[WorkflowState]:
#
# Hint: Use SQL WHERE created_at BETWEEN ? AND ?
# Remember: dates are stored as ISO format strings


# =============================================================================
# EXAMPLE USAGE
# =============================================================================
if __name__ == "__main__":
    from datetime import date
    
    repo = WorkflowRepository()
    
    # Create a test run
    state = WorkflowState(
        status="completed",
        input=DigestRequest(
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 31),
        ),
    )
    
    # Save it
    repo.save(state)
    print(f"Saved run: {state.run_id}")
    
    # Load it back
    loaded = repo.get(state.run_id)
    print(f"Loaded run: {loaded.run_id}, status: {loaded.status}")
    
    # List all runs
    all_runs = repo.list_runs()
    print(f"Total runs: {len(all_runs)}")
