"""
Trace view for workflow observability.

Provides timeline visualization of workflow execution,
useful for debugging and performance analysis.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from src.workflows.events import WorkflowEvent
from src.persistence.event_store import SQLiteEventStore


@dataclass
class TraceSpan:
    """
    A single span in a trace timeline.
    
    Represents one node execution with timing.
    """
    span_id: str
    node_name: Optional[str]
    event_type: str
    timestamp: datetime
    duration_ms: Optional[int]
    parent_span_id: Optional[str]
    payload_summary: Optional[dict]
    status: str  # "ok", "error", "pending"


@dataclass
class TraceView:
    """
    Complete trace view for a workflow run.
    
    Contains all spans, timing info, and summary stats.
    """
    run_id: str
    status: str
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    total_duration_ms: Optional[int]
    spans: list[TraceSpan]
    node_summary: dict[str, dict]  # node_name -> {count, total_ms, avg_ms}
    event_count: int
    error_count: int


def build_trace_view(run_id: str, events: list[WorkflowEvent]) -> TraceView:
    """
    Build a trace view from workflow events.
    
    Args:
        run_id: The workflow run ID
        events: List of events for this run
        
    Returns:
        TraceView with timeline and statistics
    """
    if not events:
        return TraceView(
            run_id=run_id,
            status="unknown",
            started_at=None,
            completed_at=None,
            total_duration_ms=None,
            spans=[],
            node_summary={},
            event_count=0,
            error_count=0,
        )
    
    # Sort events by timestamp
    sorted_events = sorted(events, key=lambda e: e.timestamp)
    
    # Build spans
    spans: list[TraceSpan] = []
    node_times: dict[str, list[int]] = {}
    error_count = 0
    workflow_status = "unknown"
    started_at = None
    completed_at = None
    
    for event in sorted_events:
        # Track workflow-level events
        if event.event_type == "workflow_started":
            started_at = event.timestamp
            workflow_status = "running"
        elif event.event_type == "workflow_completed":
            completed_at = event.timestamp
            workflow_status = "completed"
        elif event.event_type == "workflow_failed":
            completed_at = event.timestamp
            workflow_status = "failed"
        elif event.event_type == "workflow_paused":
            workflow_status = "paused"
        elif event.event_type == "workflow_resumed":
            workflow_status = "running"
        
        # Track node-level events
        if event.event_type == "node_failed":
            error_count += 1
        
        # Build span
        status = "ok"
        if event.event_type == "node_failed":
            status = "error"
        elif event.event_type == "node_started":
            status = "pending"
        
        # Summarize payload (avoid large data in trace view)
        payload_summary = None
        if event.payload:
            payload_summary = _summarize_payload(event.payload)
        
        span = TraceSpan(
            span_id=event.event_id,
            node_name=event.node_name,
            event_type=event.event_type,
            timestamp=event.timestamp,
            duration_ms=event.duration_ms,
            parent_span_id=event.parent_event_id,
            payload_summary=payload_summary,
            status=status,
        )
        spans.append(span)
        
        # Track node timing
        if event.node_name and event.duration_ms is not None:
            if event.node_name not in node_times:
                node_times[event.node_name] = []
            node_times[event.node_name].append(event.duration_ms)
    
    # Build node summary
    node_summary = {}
    for node_name, times in node_times.items():
        node_summary[node_name] = {
            "count": len(times),
            "total_ms": sum(times),
            "avg_ms": sum(times) // len(times) if times else 0,
            "min_ms": min(times) if times else 0,
            "max_ms": max(times) if times else 0,
        }
    
    # Calculate total duration
    total_duration_ms = None
    if started_at and completed_at:
        total_duration_ms = int((completed_at - started_at).total_seconds() * 1000)
    
    return TraceView(
        run_id=run_id,
        status=workflow_status,
        started_at=started_at,
        completed_at=completed_at,
        total_duration_ms=total_duration_ms,
        spans=spans,
        node_summary=node_summary,
        event_count=len(events),
        error_count=error_count,
    )


def _summarize_payload(payload: dict) -> dict:
    """
    Summarize payload for trace view.
    
    Truncates large data, shows counts instead of full arrays.
    """
    summary = {}
    for key, value in payload.items():
        if isinstance(value, list):
            summary[key] = f"[{len(value)} items]"
        elif isinstance(value, dict):
            summary[key] = f"{{...{len(value)} keys}}"
        elif isinstance(value, str) and len(value) > 100:
            summary[key] = value[:100] + "..."
        else:
            summary[key] = value
    return summary


def get_trace_view(run_id: str, event_store: Optional[SQLiteEventStore] = None) -> TraceView:
    """
    Get trace view for a workflow run.
    
    Args:
        run_id: The workflow run ID
        event_store: Event store (creates new if not provided)
        
    Returns:
        TraceView for the run
    """
    if event_store is None:
        event_store = SQLiteEventStore()
    
    events = event_store.get_events_for_run(run_id)
    return build_trace_view(run_id, events)


def format_trace_timeline(trace: TraceView) -> str:
    """
    Format trace as ASCII timeline for debugging.
    
    Example output:
    Run: abc-123 | Status: completed | Duration: 145ms
    ────────────────────────────────────────────────────
    10:30:00.000 │ workflow_started
    10:30:00.001 │ ├─ validate_input (started)
    10:30:00.005 │ ├─ validate_input (completed, 4ms)
    10:30:00.006 │ ├─ fetch_trades (started)
    10:30:00.050 │ ├─ fetch_trades (completed, 44ms)
    ...
    """
    lines = []
    
    # Header
    duration_str = f"{trace.total_duration_ms}ms" if trace.total_duration_ms else "—"
    lines.append(f"Run: {trace.run_id} | Status: {trace.status} | Duration: {duration_str}")
    lines.append("─" * 60)
    
    # Spans
    for span in trace.spans:
        time_str = span.timestamp.strftime("%H:%M:%S.%f")[:-3]
        
        if span.node_name:
            event_short = span.event_type.replace("node_", "")
            duration_str = f", {span.duration_ms}ms" if span.duration_ms else ""
            lines.append(f"{time_str} │ ├─ {span.node_name} ({event_short}{duration_str})")
        else:
            lines.append(f"{time_str} │ {span.event_type}")
    
    # Summary
    lines.append("─" * 60)
    lines.append(f"Events: {trace.event_count} | Errors: {trace.error_count}")
    
    if trace.node_summary:
        lines.append("\nNode Timing:")
        for node, stats in trace.node_summary.items():
            lines.append(f"  {node}: {stats['avg_ms']}ms avg ({stats['count']} calls)")
    
    return "\n".join(lines)
