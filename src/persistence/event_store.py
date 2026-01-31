"""
Event store for workflow audit trail.

Persists WorkflowEvents to SQLite for:
- Audit/compliance
- Debugging
- Replay verification
"""

import json
import sqlite3
from datetime import datetime
from decimal import Decimal
from typing import Optional

from src.workflows.events import WorkflowEvent
from src.persistence.database import get_connection, init_schema


class CustomEncoder(json.JSONEncoder):
    """JSON encoder that handles Decimal and datetime types."""
    def default(self, obj):
        if isinstance(obj, Decimal):
            return str(obj)
        if isinstance(obj, datetime):
            return obj.isoformat()
        return super().default(obj)


def _serialize_event(event: WorkflowEvent) -> dict:
    """Convert WorkflowEvent to database row values."""
    return {
        "event_id": event.event_id,
        "run_id": event.run_id,
        "event_type": event.event_type,
        "node_name": event.node_name,
        "timestamp": event.timestamp.isoformat(),
        "duration_ms": event.duration_ms,
        "payload_json": json.dumps(event.payload, cls=CustomEncoder),
        "correlation_id": event.correlation_id,
        "parent_event_id": event.parent_event_id,
    }


def _deserialize_event(row: sqlite3.Row) -> WorkflowEvent:
    """Reconstruct WorkflowEvent from database row."""
    return WorkflowEvent(
        event_id=row["event_id"],
        run_id=row["run_id"],
        event_type=row["event_type"],
        node_name=row["node_name"],
        timestamp=datetime.fromisoformat(row["timestamp"]),
        duration_ms=row["duration_ms"],
        payload=json.loads(row["payload_json"]) if row["payload_json"] else {},
        correlation_id=row["correlation_id"],
        parent_event_id=row["parent_event_id"],
    )


class SQLiteEventStore:
    """
    SQLite-backed event store.
    
    Implements append-only event storage with query capabilities.
    """
    
    def __init__(self, conn: Optional[sqlite3.Connection] = None):
        """
        Initialize event store.
        
        Args:
            conn: Database connection. If None, creates new connection.
        """
        self.conn = conn or get_connection()
        init_schema(self.conn)
    
    def append(self, event: WorkflowEvent) -> None:
        """
        Persist a single event.
        
        Events are immutable once stored.
        """
        data = _serialize_event(event)
        
        self.conn.execute("""
            INSERT INTO workflow_events (
                event_id, run_id, event_type, node_name,
                timestamp, duration_ms, payload_json,
                correlation_id, parent_event_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            data["event_id"],
            data["run_id"],
            data["event_type"],
            data["node_name"],
            data["timestamp"],
            data["duration_ms"],
            data["payload_json"],
            data["correlation_id"],
            data["parent_event_id"],
        ))
        self.conn.commit()
    
    def append_batch(self, events: list[WorkflowEvent]) -> None:
        """
        Persist multiple events in a single transaction.
        
        More efficient than calling append() repeatedly.
        """
        if not events:
            return
        
        rows = [_serialize_event(e) for e in events]
        
        self.conn.executemany("""
            INSERT INTO workflow_events (
                event_id, run_id, event_type, node_name,
                timestamp, duration_ms, payload_json,
                correlation_id, parent_event_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [
            (r["event_id"], r["run_id"], r["event_type"], r["node_name"],
             r["timestamp"], r["duration_ms"], r["payload_json"],
             r["correlation_id"], r["parent_event_id"])
            for r in rows
        ])
        self.conn.commit()
    
    def get_events_for_run(self, run_id: str) -> list[WorkflowEvent]:
        """
        Retrieve all events for a workflow run.
        
        Returns events ordered by timestamp (oldest first).
        """
        cursor = self.conn.execute(
            """SELECT * FROM workflow_events 
               WHERE run_id = ? 
               ORDER BY timestamp ASC""",
            (run_id,)
        )
        return [_deserialize_event(row) for row in cursor.fetchall()]
    
    def get_events_by_type(
        self,
        run_id: str,
        event_type: str,
    ) -> list[WorkflowEvent]:
        """
        Get events of a specific type for a run.
        
        Useful for finding all node_completed events, etc.
        """
        cursor = self.conn.execute(
            """SELECT * FROM workflow_events 
               WHERE run_id = ? AND event_type = ?
               ORDER BY timestamp ASC""",
            (run_id, event_type)
        )
        return [_deserialize_event(row) for row in cursor.fetchall()]
    
    def get_event_count(self, run_id: str) -> int:
        """Get total number of events for a run."""
        cursor = self.conn.execute(
            "SELECT COUNT(*) FROM workflow_events WHERE run_id = ?",
            (run_id,)
        )
        return cursor.fetchone()[0]


# =============================================================================
# EXAMPLE USAGE
# =============================================================================
if __name__ == "__main__":
    from src.workflows.events import create_workflow_event, create_node_event
    
    store = SQLiteEventStore()
    
    run_id = "test-run-001"
    
    # Create some events
    events = [
        create_workflow_event(run_id, "workflow_started"),
        create_node_event(run_id, "validate_input", "node_started"),
        create_node_event(run_id, "validate_input", "node_completed", duration_ms=10),
    ]
    
    # Store them
    store.append_batch(events)
    print(f"Stored {len(events)} events")
    
    # Retrieve them
    loaded = store.get_events_for_run(run_id)
    print(f"Loaded {len(loaded)} events:")
    for e in loaded:
        print(f"  {e.event_type}: {e.node_name or 'workflow'}")
