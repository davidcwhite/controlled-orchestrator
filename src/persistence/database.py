"""
Database connection and schema management.

Uses SQLite for simplicity. Schema supports:
- Workflow runs (metadata + state snapshots)
- Events (full audit trail)
"""

import sqlite3
from pathlib import Path
from typing import Optional

# Default database location
DEFAULT_DB_PATH = Path(__file__).parent.parent.parent / "data" / "orchestrator.db"


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """
    Get a database connection.
    
    Args:
        db_path: Path to SQLite database. If None, uses default.
        
    Returns:
        SQLite connection with row factory enabled.
    """
    path = db_path or DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row  # Enable dict-like access
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    """
    Initialize database schema.
    
    Creates tables if they don't exist. Safe to call multiple times.
    """
    conn.executescript("""
        -- Workflow runs table
        CREATE TABLE IF NOT EXISTS workflow_runs (
            run_id TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            current_node TEXT,
            input_json TEXT NOT NULL,
            intermediate_json TEXT,
            output_json TEXT,
            error_message TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            -- HITL fields (M4)
            paused_at_node TEXT,
            pending_approval INTEGER DEFAULT 0,
            approval_requested_at TEXT,
            approved_by TEXT,
            approved_at TEXT,
            approval_notes TEXT
        );
        
        -- Events table (audit trail)
        CREATE TABLE IF NOT EXISTS workflow_events (
            event_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            node_name TEXT,
            timestamp TEXT NOT NULL,
            duration_ms INTEGER,
            payload_json TEXT,
            correlation_id TEXT,
            parent_event_id TEXT,
            FOREIGN KEY (run_id) REFERENCES workflow_runs(run_id)
        );
        
        -- Index for efficient event queries
        CREATE INDEX IF NOT EXISTS idx_events_run_id ON workflow_events(run_id);
        CREATE INDEX IF NOT EXISTS idx_events_timestamp ON workflow_events(timestamp);
    """)
    conn.commit()


def reset_database(conn: sqlite3.Connection) -> None:
    """
    Drop all tables and recreate schema.
    
    WARNING: This deletes all data. Use only for testing.
    """
    conn.executescript("""
        DROP TABLE IF EXISTS workflow_events;
        DROP TABLE IF EXISTS workflow_runs;
    """)
    init_schema(conn)


# =============================================================================
# EXAMPLE USAGE
# =============================================================================
if __name__ == "__main__":
    conn = get_connection()
    init_schema(conn)
    print(f"Database initialized at: {DEFAULT_DB_PATH}")
    
    # Verify tables exist
    cursor = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    )
    tables = [row[0] for row in cursor.fetchall()]
    print(f"Tables: {tables}")
    conn.close()
