"""
FastAPI routes for workflow management.

Endpoints:
- POST /runs           - Start a new workflow run
- GET  /runs           - List workflow runs
- GET  /runs/{id}      - Get a specific run
- POST /runs/{id}/approve - Approve a paused run
- POST /runs/{id}/resume  - Resume a paused run
- GET  /runs/{id}/events  - Get event timeline
"""

import logging
from datetime import date, datetime
from typing import Optional
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from src.workflows.state import WorkflowState, DigestRequest, DigestOutput
from src.workflows.events import WorkflowEvent
from src.persistence.repository import WorkflowRepository
from src.persistence.event_store import SQLiteEventStore

logger = logging.getLogger("orchestrator.api")

router = APIRouter(prefix="/runs", tags=["runs"])


# =============================================================================
# REQUEST/RESPONSE MODELS
# =============================================================================

class CreateRunRequest(BaseModel):
    """Request body for creating a new workflow run."""
    start_date: date
    end_date: date
    tickers: Optional[list[str]] = None
    currencies: Optional[list[str]] = None
    issuers: Optional[list[str]] = None
    require_approval: bool = False  # If True, pause before finalize


class ApproveRequest(BaseModel):
    """Request body for approving a paused run."""
    approved_by: str
    notes: Optional[str] = None
    # Optional: allow editing the digest before approval
    edited_subject: Optional[str] = None
    edited_body_text: Optional[str] = None
    edited_body_html: Optional[str] = None


class ResumeRequest(BaseModel):
    """Request body for resuming a paused run."""
    # Empty for now, but could include options


class RunSummary(BaseModel):
    """Summary of a workflow run for list view."""
    run_id: str
    status: str
    created_at: datetime
    updated_at: datetime
    trade_count: Optional[int] = None
    pending_approval: bool = False
    
    model_config = {"from_attributes": True}


class RunDetail(BaseModel):
    """Full details of a workflow run."""
    run_id: str
    status: str
    current_node: Optional[str]
    created_at: datetime
    updated_at: datetime
    
    # Input
    input_start_date: Optional[date] = None
    input_end_date: Optional[date] = None
    input_filters: Optional[dict] = None
    
    # Results
    trade_count: Optional[int] = None
    total_notional: Optional[str] = None
    validation_passed: Optional[bool] = None
    validation_errors: list[str] = []
    
    # HITL
    pending_approval: bool = False
    paused_at_node: Optional[str] = None
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None
    
    # Output
    digest_subject: Optional[str] = None
    
    # Error
    error_message: Optional[str] = None


class EventSummary(BaseModel):
    """Summary of a workflow event."""
    event_id: str
    event_type: str
    node_name: Optional[str]
    timestamp: datetime
    duration_ms: Optional[int] = None


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def get_repository() -> WorkflowRepository:
    """Get a repository instance."""
    return WorkflowRepository()


def get_event_store() -> SQLiteEventStore:
    """Get an event store instance."""
    return SQLiteEventStore()


def state_to_detail(state: WorkflowState) -> RunDetail:
    """Convert WorkflowState to RunDetail response."""
    return RunDetail(
        run_id=state.run_id,
        status=state.status,
        current_node=state.current_node,
        created_at=state.created_at,
        updated_at=state.updated_at,
        input_start_date=state.input.start_date if state.input else None,
        input_end_date=state.input.end_date if state.input else None,
        input_filters={
            "tickers": state.input.tickers,
            "currencies": state.input.currencies,
            "issuers": state.input.issuers,
        } if state.input else None,
        trade_count=len(state.intermediate.filtered_trades) if state.intermediate else None,
        total_notional=str(state.output.total_notional) if state.output else None,
        validation_passed=state.intermediate.validation_passed if state.intermediate else None,
        validation_errors=state.intermediate.validation_errors if state.intermediate else [],
        pending_approval=state.pending_approval,
        paused_at_node=state.paused_at_node,
        approved_by=state.approved_by,
        approved_at=state.approved_at,
        digest_subject=state.output.subject if state.output else (
            state.intermediate.draft_digest.subject if state.intermediate and state.intermediate.draft_digest else None
        ),
        error_message=state.error_message,
    )


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.post("", response_model=RunDetail, status_code=201)
async def create_run(request: CreateRunRequest):
    """
    Start a new workflow run.
    
    If require_approval is True, the workflow will pause after
    draft_digest and wait for approval before finalizing.
    """
    from src.workflows.digest_workflow import run_digest_workflow_with_approval
    
    logger.info(
        f"POST /runs - Creating workflow: {request.start_date} to {request.end_date}, "
        f"require_approval={request.require_approval}"
    )
    
    digest_request = DigestRequest(
        start_date=request.start_date,
        end_date=request.end_date,
        tickers=request.tickers,
        currencies=request.currencies,
        issuers=request.issuers,
    )
    
    state, events = run_digest_workflow_with_approval(
        request=digest_request,
        require_approval=request.require_approval,
    )
    
    logger.info(f"POST /runs - Workflow completed: run_id={state.run_id}, status={state.status}")
    
    # Persist
    repo = get_repository()
    event_store = get_event_store()
    
    repo.save(state)
    event_store.append_batch(events)
    
    return state_to_detail(state)


@router.get("", response_model=list[RunSummary])
async def list_runs(
    status: Optional[str] = Query(None, description="Filter by status"),
    limit: int = Query(100, ge=1, le=1000),
):
    """List workflow runs, optionally filtered by status."""
    repo = get_repository()
    runs = repo.list_runs(status=status, limit=limit)
    
    return [
        RunSummary(
            run_id=r.run_id,
            status=r.status,
            created_at=r.created_at,
            updated_at=r.updated_at,
            trade_count=len(r.intermediate.filtered_trades) if r.intermediate else None,
            pending_approval=r.pending_approval,
        )
        for r in runs
    ]


@router.get("/{run_id}", response_model=RunDetail)
async def get_run(run_id: str):
    """Get details of a specific workflow run."""
    repo = get_repository()
    state = repo.get(run_id)
    
    if state is None:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    
    return state_to_detail(state)


@router.post("/{run_id}/approve", response_model=RunDetail)
async def approve_run(run_id: str, request: ApproveRequest):
    """
    Approve a paused workflow run.
    
    Optionally edit the digest before approval.
    The run remains paused until resume is called.
    """
    repo = get_repository()
    state = repo.get(run_id)
    
    if state is None:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    
    if state.status != "paused":
        raise HTTPException(
            status_code=400, 
            detail=f"Run is not paused (status: {state.status})"
        )
    
    if not state.pending_approval:
        raise HTTPException(
            status_code=400,
            detail="Run is not pending approval"
        )
    
    # Apply edits if provided
    if state.intermediate.draft_digest:
        if request.edited_subject:
            state.intermediate.draft_digest.subject = request.edited_subject
        if request.edited_body_text:
            state.intermediate.draft_digest.body_text = request.edited_body_text
        if request.edited_body_html:
            state.intermediate.draft_digest.body_html = request.edited_body_html
    
    # Record approval
    state.approved_by = request.approved_by
    state.approved_at = datetime.utcnow()
    state.approval_notes = request.notes
    state.pending_approval = False
    state.updated_at = datetime.utcnow()
    
    repo.save(state)
    
    return state_to_detail(state)


@router.post("/{run_id}/resume", response_model=RunDetail)
async def resume_run(run_id: str, request: ResumeRequest):
    """
    Resume a paused workflow run.
    
    The run must be approved first (pending_approval = False).
    Continues execution from where it paused.
    """
    from src.workflows.digest_workflow import resume_workflow
    
    repo = get_repository()
    event_store = get_event_store()
    
    state = repo.get(run_id)
    
    if state is None:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    
    if state.status != "paused":
        raise HTTPException(
            status_code=400,
            detail=f"Run is not paused (status: {state.status})"
        )
    
    if state.pending_approval:
        raise HTTPException(
            status_code=400,
            detail="Run must be approved before resuming"
        )
    
    # Resume the workflow
    state, events = resume_workflow(state)
    
    # Persist updated state and new events
    repo.save(state)
    event_store.append_batch(events)
    
    return state_to_detail(state)


@router.get("/{run_id}/events", response_model=list[EventSummary])
async def get_run_events(run_id: str):
    """Get the event timeline for a workflow run."""
    repo = get_repository()
    event_store = get_event_store()
    
    state = repo.get(run_id)
    if state is None:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    
    events = event_store.get_events_for_run(run_id)
    
    return [
        EventSummary(
            event_id=e.event_id,
            event_type=e.event_type,
            node_name=e.node_name,
            timestamp=e.timestamp,
            duration_ms=e.duration_ms,
        )
        for e in events
    ]


@router.get("/{run_id}/trace")
async def get_run_trace(run_id: str):
    """
    Get trace view for a workflow run.
    
    Returns timeline, node timing, and execution summary.
    """
    from src.observability.tracing import get_trace_view
    
    repo = get_repository()
    event_store = get_event_store()
    
    state = repo.get(run_id)
    if state is None:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    
    trace = get_trace_view(run_id, event_store)
    
    return {
        "run_id": trace.run_id,
        "status": trace.status,
        "started_at": trace.started_at.isoformat() if trace.started_at else None,
        "completed_at": trace.completed_at.isoformat() if trace.completed_at else None,
        "total_duration_ms": trace.total_duration_ms,
        "event_count": trace.event_count,
        "error_count": trace.error_count,
        "node_summary": trace.node_summary,
        "spans": [
            {
                "span_id": s.span_id,
                "node_name": s.node_name,
                "event_type": s.event_type,
                "timestamp": s.timestamp.isoformat(),
                "duration_ms": s.duration_ms,
                "status": s.status,
                "payload_summary": s.payload_summary,
            }
            for s in trace.spans
        ],
    }
