"""
Workflow event models for audit and observability.

Every node emits events that are persisted for:
- Audit trail (governance requirement)
- Debugging and replay
- Observability (latency, success rates)
"""

from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field
import uuid


# =============================================================================
# EVENT TYPES
# =============================================================================
# Each event type serves a specific audit/observability purpose.

EventType = Literal[
    "workflow_started",    # Run initiated
    "workflow_completed",  # Run finished successfully
    "workflow_failed",     # Run ended with error
    "workflow_paused",     # Waiting for human approval (M4)
    "workflow_resumed",    # Continued after approval (M4)
    "node_started",        # A node began execution
    "node_completed",      # A node finished successfully
    "node_failed",         # A node threw an exception
    "state_snapshot",      # Full state captured (for replay)
]


# =============================================================================
# EVENT MODEL
# =============================================================================

class WorkflowEvent(BaseModel):
    """A single audit event emitted during workflow execution."""
    
    # Identity
    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    run_id: str  # Links to WorkflowState.run_id
    
    # Event classification
    event_type: EventType
    node_name: Optional[str] = None  # Which node emitted this (None for workflow-level events)
    
    # Timing
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    duration_ms: Optional[int] = None  # How long the operation took (for _completed events)
    
    # Payload - flexible dict for event-specific data
    # Examples:
    #   node_started:   {"input_summary": "5 filters applied"}
    #   node_completed: {"output_summary": "fetched 42 trades"}
    #   node_failed:    {"error": "Connection timeout", "retryable": true}
    payload: dict[str, Any] = Field(default_factory=dict)
    
    # Correlation IDs for distributed tracing (useful when calling external systems)
    correlation_id: Optional[str] = None  # Links related events across systems
    parent_event_id: Optional[str] = None  # For hierarchical event chains


# =============================================================================
# EVENT STORE INTERFACE (will be implemented in persistence layer)
# =============================================================================

class EventStore:
    """
    Interface for persisting events. 
    Actual implementation lives in src/persistence/.
    """
    
    def append(self, event: WorkflowEvent) -> None:
        """Persist a single event."""
        raise NotImplementedError
    
    def get_events_for_run(self, run_id: str) -> list[WorkflowEvent]:
        """Retrieve all events for a workflow run, ordered by timestamp."""
        raise NotImplementedError


# =============================================================================
# EVENT FACTORY HELPERS
# =============================================================================
# These helpers ensure consistent event creation across the codebase.

def create_workflow_event(
    run_id: str,
    event_type: EventType,
    payload: Optional[dict] = None,
    correlation_id: Optional[str] = None,
) -> WorkflowEvent:
    """Create a workflow-level event (not tied to a specific node)."""
    return WorkflowEvent(
        run_id=run_id,
        event_type=event_type,
        node_name=None,
        payload=payload or {},
        correlation_id=correlation_id,
    )


# =============================================================================
# YOUR TURN: Implement this function
# =============================================================================
# 
# This factory creates events for node execution. It's used like this:
#
#   start_event = create_node_event(
#       run_id="abc-123",
#       node_name="fetch_trades",
#       event_type="node_started",
#       payload={"filters": {"currencies": ["USD"]}}
#   )
#   
#   # ... node executes ...
#   
#   end_event = create_node_event(
#       run_id="abc-123", 
#       node_name="fetch_trades",
#       event_type="node_completed",
#       payload={"trade_count": 42},
#       duration_ms=150,
#       parent_event_id=start_event.event_id,  # Links to the start event
#   )
#
# Requirements:
# 1. Return a WorkflowEvent with the provided parameters
# 2. node_name is REQUIRED (raise ValueError if None or empty)
# 3. event_type must be one of: "node_started", "node_completed", "node_failed"
#    (raise ValueError for other types - those are workflow-level events)
# 4. duration_ms should only be set for "node_completed" or "node_failed"
#

def create_node_event(
    run_id: str,
    node_name: str,
    event_type: EventType,
    payload: Optional[dict] = None,
    duration_ms: Optional[int] = None,
    parent_event_id: Optional[str] = None,
    correlation_id: Optional[str] = None,
) -> WorkflowEvent:
    """
    Create an event for node execution.
    
    Args:
        run_id: The workflow run ID
        node_name: Name of the node (e.g., "fetch_trades", "validate_digest")
        event_type: Must be "node_started", "node_completed", or "node_failed"
        payload: Optional event-specific data
        duration_ms: Execution time (only for completed/failed events)
        parent_event_id: Links to a related event (e.g., start -> complete)
        correlation_id: For distributed tracing
        
    Returns:
        WorkflowEvent configured for node-level tracking
        
    Raises:
        ValueError: If node_name is empty or event_type is not a node event
    """
    # TODO: Implement this function
    # 
    # Hint 1: Check that node_name is not None or empty string
    # Hint 2: Check that event_type is one of the allowed node event types
    # Hint 3: Create and return the WorkflowEvent with all fields populated

    if not node_name:
        raise ValueError("Node name cannot be empty")
    if event_type not in ["node_started", "node_completed", "node_failed"]:
        raise ValueError("Invalid event type for node event")
    return WorkflowEvent(
        run_id=run_id,
        event_type=event_type,
        node_name=node_name,
        payload=payload or {},
        duration_ms=duration_ms,
        parent_event_id=parent_event_id,
        correlation_id=correlation_id,
    )


# =============================================================================
# EXAMPLE USAGE (delete this section later)
# =============================================================================
if __name__ == "__main__":
    # Test workflow-level event
    evt = create_workflow_event(
        run_id="test-run-123",
        event_type="workflow_started",
        payload={"trigger": "api_request"},
    )
    print("Workflow event:")
    print(evt.model_dump_json(indent=2))
    
    # TODO: Uncomment after you implement create_node_event
    node_evt = create_node_event(
        run_id="test-run-123",
        node_name="fetch_trades",
        event_type="node_started",
    )
    print("\nNode event:")
    print(node_evt.model_dump_json(indent=2))
