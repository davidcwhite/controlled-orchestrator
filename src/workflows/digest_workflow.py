"""
Bond Trades Digest Workflow.

This is the core workflow definition using LangGraph. It implements
explicit, coded control flow where each node:
- Takes state
- Returns updated state
- Emits events

The LLM does NOT control the flow — that's determined by the graph structure.
"""

import logging
from datetime import datetime
from decimal import Decimal
from typing import Annotated, TypedDict

from langgraph.graph import StateGraph, START, END

from src.workflows.state import (
    WorkflowState,
    DigestRequest,
    DigestOutput,
    IntermediateState,
    Trade,
)
from src.workflows.events import WorkflowEvent, create_node_event
from src.adapters.trade_api import TradeAPIClient

logger = logging.getLogger("orchestrator.workflow")


# =============================================================================
# STATE FOR LANGGRAPH
# =============================================================================
# LangGraph uses TypedDict for state. We bridge to our Pydantic models.

class GraphState(TypedDict):
    """State that flows through the LangGraph workflow."""
    workflow_state: WorkflowState
    events: list[WorkflowEvent]


def emit_event(state: GraphState, event: WorkflowEvent) -> None:
    """Helper to append an event to the state's event list."""
    state["events"].append(event)


# =============================================================================
# NODE: validate_input
# =============================================================================

def validate_input(state: GraphState) -> GraphState:
    """
    Validate the input request.
    
    Checks:
    - start_date <= end_date
    - At least one filter or date range specified
    """
    ws = state["workflow_state"]
    run_id = ws.run_id
    
    logger.info(f"[{run_id[:8]}] validate_input: Starting validation")
    
    # Emit start event
    start_evt = create_node_event(
        run_id=run_id,
        node_name="validate_input",
        event_type="node_started",
    )
    emit_event(state, start_evt)
    
    ws.current_node = "validate_input"
    ws.status = "running"
    
    errors = []
    
    if ws.input is None:
        errors.append("Input request is required")
    else:
        if ws.input.start_date > ws.input.end_date:
            errors.append("start_date must be <= end_date")
    
    if errors:
        ws.status = "failed"
        ws.error_message = "; ".join(errors)
        logger.error(f"[{run_id[:8]}] validate_input: FAILED - {errors}")
        emit_event(state, create_node_event(
            run_id=run_id,
            node_name="validate_input",
            event_type="node_failed",
            payload={"errors": errors},
            parent_event_id=start_evt.event_id,
        ))
    else:
        logger.info(f"[{run_id[:8]}] validate_input: PASSED")
        emit_event(state, create_node_event(
            run_id=run_id,
            node_name="validate_input",
            event_type="node_completed",
            payload={"validation": "passed"},
            parent_event_id=start_evt.event_id,
        ))
    
    ws.updated_at = datetime.utcnow()
    return state


# =============================================================================
# NODE: fetch_trades
# =============================================================================

def fetch_trades(state: GraphState) -> GraphState:
    """
    Fetch trades from the data source.
    
    Uses the TradeAPIClient adapter (fixture mode for now).
    """
    ws = state["workflow_state"]
    run_id = ws.run_id
    
    logger.info(f"[{run_id[:8]}] fetch_trades: Fetching trades from {ws.input.start_date} to {ws.input.end_date}")
    
    start_evt = create_node_event(
        run_id=run_id,
        node_name="fetch_trades",
        event_type="node_started",
    )
    emit_event(state, start_evt)
    
    ws.current_node = "fetch_trades"
    start_time = datetime.utcnow()
    
    try:
        client = TradeAPIClient(fixture_mode=True)
        trades = client.fetch_trades(
            start_date=ws.input.start_date,
            end_date=ws.input.end_date,
        )
        
        ws.intermediate.raw_trades = trades
        
        duration_ms = int((datetime.utcnow() - start_time).total_seconds() * 1000)
        logger.info(f"[{run_id[:8]}] fetch_trades: Fetched {len(trades)} trades in {duration_ms}ms")
        emit_event(state, create_node_event(
            run_id=run_id,
            node_name="fetch_trades",
            event_type="node_completed",
            payload={"trade_count": len(trades)},
            duration_ms=duration_ms,
            parent_event_id=start_evt.event_id,
        ))
        
    except Exception as e:
        ws.status = "failed"
        ws.error_message = str(e)
        emit_event(state, create_node_event(
            run_id=run_id,
            node_name="fetch_trades",
            event_type="node_failed",
            payload={"error": str(e)},
            parent_event_id=start_evt.event_id,
        ))
    
    ws.updated_at = datetime.utcnow()
    return state


# =============================================================================
# NODE: filter_aggregate
# =============================================================================

def filter_aggregate(state: GraphState) -> GraphState:
    """
    Apply filters and compute aggregations.
    
    This is a DETERMINISTIC node — same input always produces same output.
    Uses pure functions from src/tools/calculations.py.
    """
    from src.tools.calculations import filter_trades, aggregate_by_field
    
    ws = state["workflow_state"]
    run_id = ws.run_id
    
    start_evt = create_node_event(
        run_id=run_id,
        node_name="filter_aggregate",
        event_type="node_started",
    )
    emit_event(state, start_evt)
    
    ws.current_node = "filter_aggregate"
    
    # Apply filters using the tools layer
    trades = filter_trades(
        ws.intermediate.raw_trades,
        tickers=ws.input.tickers,
        currencies=ws.input.currencies,
        issuers=ws.input.issuers,
    )
    
    ws.intermediate.filtered_trades = trades
    
    # Compute aggregations using the tools layer
    by_currency = aggregate_by_field(trades, "currency")
    by_issuer = aggregate_by_field(trades, "issuer")
    by_side = aggregate_by_field(trades, "side")
    
    # Convert Decimals to strings for JSON serialization
    ws.intermediate.aggregations = {
        "by_currency": {k: str(v) for k, v in by_currency.items()},
        "by_issuer": {k: str(v) for k, v in by_issuer.items()},
        "by_side": {k: str(v) for k, v in by_side.items()},
    }
    
    emit_event(state, create_node_event(
        run_id=run_id,
        node_name="filter_aggregate",
        event_type="node_completed",
        payload={
            "filtered_count": len(trades),
            "currencies": list(by_currency.keys()),
        },
        parent_event_id=start_evt.event_id,
    ))
    
    ws.updated_at = datetime.utcnow()
    return state


# =============================================================================
# NODE: draft_digest (LLM-POWERED)
# =============================================================================
#
# This node generates the email digest content using an LLM.
# Falls back to mock LLM if no API key is configured.

def draft_digest(state: GraphState) -> GraphState:
    """
    Generate the email digest content using LLM.
    
    Uses OpenAI if OPENAI_API_KEY is set, otherwise uses mock LLM.
    The LLM generates a professional email digest from trade data.
    """
    import json
    from src.adapters.llm import get_llm_adapter
    from src.tools.calculations import calculate_total_notional, calculate_net_notional
    
    ws = state["workflow_state"]
    run_id = ws.run_id
    
    logger.info(f"[{run_id[:8]}] draft_digest: Starting LLM digest generation")
    
    start_evt = create_node_event(
        run_id=run_id,
        node_name="draft_digest",
        event_type="node_started",
    )
    emit_event(state, start_evt)
    
    ws.current_node = "draft_digest"
    
    # Calculate metrics from filtered trades
    trades = ws.intermediate.filtered_trades
    trade_count = len(trades)
    total_notional = calculate_total_notional(trades)
    net_notional = calculate_net_notional(trades)
    
    # Get LLM adapter (auto-selects OpenAI or mock)
    llm = get_llm_adapter("auto")
    logger.info(f"[{run_id[:8]}] draft_digest: Using LLM adapter: {type(llm).__name__}")
    
    # Generate digest using LLM
    llm_response = llm.generate_digest(
        trades=trades,
        total_notional=total_notional,
        net_notional=net_notional,
        start_date=str(ws.input.start_date),
        end_date=str(ws.input.end_date),
    )
    
    # Parse LLM response
    try:
        content = json.loads(llm_response.content)
        subject = content.get("subject", f"Bond Trades Digest: {ws.input.start_date} to {ws.input.end_date}")
        body_text = content.get("body_text", "")
        body_html = content.get("body_html", f"<html><body>{body_text}</body></html>")
    except json.JSONDecodeError:
        # Fallback if LLM doesn't return valid JSON
        subject = f"Bond Trades Digest: {ws.input.start_date} to {ws.input.end_date}"
        body_text = llm_response.content
        body_html = f"<html><body>{llm_response.content}</body></html>"
    
    # Create digest output
    digest = DigestOutput(
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        trade_count=trade_count,
        total_notional=total_notional,
    )
    ws.intermediate.draft_digest = digest
    
    logger.info(
        f"[{run_id[:8]}] draft_digest: Generated digest using {llm_response.model}, "
        f"tokens={llm_response.total_tokens}"
    )
    
    # Emit completion event with LLM metadata
    emit_event(state, create_node_event(
        run_id=run_id,
        node_name="draft_digest",
        event_type="node_completed",
        payload={
            "trade_count": trade_count,
            "total_notional": str(total_notional),
            "llm_model": llm_response.model,
            "llm_tokens": llm_response.total_tokens,
        },
        parent_event_id=start_evt.event_id,
    ))
    
    ws.updated_at = datetime.utcnow()
    return state


# =============================================================================
# NODE: validate_digest
# =============================================================================

def validate_digest(state: GraphState) -> GraphState:
    """
    Validate the draft digest against schema and policy rules.
    
    Uses the centralized validators from src/tools/validators.py:
    - Schema validation (required fields, types)
    - Content validation (forbidden words, PII)
    - Business rules (trade count, notional matches)
    """
    from src.tools.validators import validate_digest_full
    
    ws = state["workflow_state"]
    run_id = ws.run_id
    
    start_evt = create_node_event(
        run_id=run_id,
        node_name="validate_digest",
        event_type="node_started",
    )
    emit_event(state, start_evt)
    
    ws.current_node = "validate_digest"
    
    draft = ws.intermediate.draft_digest
    
    if draft is None:
        errors = ["No draft digest to validate"]
        warnings = []
    else:
        # Use the comprehensive validator from tools layer
        result = validate_digest_full(
            digest=draft,
            trades=ws.intermediate.filtered_trades,
        )
        errors = result.errors
        warnings = result.warnings
    
    ws.intermediate.validation_errors = errors
    ws.intermediate.validation_passed = len(errors) == 0
    
    emit_event(state, create_node_event(
        run_id=run_id,
        node_name="validate_digest",
        event_type="node_completed",
        payload={
            "passed": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
        },
        parent_event_id=start_evt.event_id,
    ))
    
    ws.updated_at = datetime.utcnow()
    return state


# =============================================================================
# NODE: finalize
# =============================================================================

def finalize(state: GraphState) -> GraphState:
    """
    Finalize the workflow run.
    
    - Copy validated digest to output
    - Set final status
    - Emit workflow_completed event
    """
    ws = state["workflow_state"]
    run_id = ws.run_id
    
    logger.info(f"[{run_id[:8]}] finalize: Finalizing workflow")
    
    start_evt = create_node_event(
        run_id=run_id,
        node_name="finalize",
        event_type="node_started",
    )
    emit_event(state, start_evt)
    
    ws.current_node = "finalize"
    
    if ws.intermediate.validation_passed:
        ws.output = ws.intermediate.draft_digest
        ws.status = "completed"
        logger.info(f"[{run_id[:8]}] finalize: Workflow COMPLETED successfully")
    else:
        ws.status = "failed"
        ws.error_message = "Validation failed: " + "; ".join(ws.intermediate.validation_errors)
        logger.error(f"[{run_id[:8]}] finalize: Workflow FAILED - {ws.error_message}")
    
    emit_event(state, create_node_event(
        run_id=run_id,
        node_name="finalize",
        event_type="node_completed",
        payload={"final_status": ws.status},
        parent_event_id=start_evt.event_id,
    ))
    
    ws.updated_at = datetime.utcnow()
    return state


# =============================================================================
# NODE: await_approval (HITL)
# =============================================================================

def await_approval(state: GraphState) -> GraphState:
    """
    Human-in-the-loop pause point.
    
    Pauses the workflow and waits for human approval.
    The workflow can be resumed via the API after approval.
    """
    ws = state["workflow_state"]
    run_id = ws.run_id
    
    start_evt = create_node_event(
        run_id=run_id,
        node_name="await_approval",
        event_type="node_started",
    )
    emit_event(state, start_evt)
    
    ws.current_node = "await_approval"
    ws.status = "paused"
    ws.pending_approval = True
    ws.paused_at_node = "await_approval"
    ws.approval_requested_at = datetime.utcnow()
    
    emit_event(state, create_node_event(
        run_id=run_id,
        node_name="await_approval",
        event_type="node_completed",
        payload={"action": "paused_for_approval"},
        parent_event_id=start_evt.event_id,
    ))
    
    ws.updated_at = datetime.utcnow()
    return state


# =============================================================================
# WORKFLOW GRAPH CONSTRUCTION
# =============================================================================

def should_continue_after_validation(state: GraphState) -> str:
    """Conditional edge: continue or stop based on validation result."""
    ws = state["workflow_state"]
    if ws.status == "failed":
        return "end"
    return "continue"


def should_pause_for_approval(state: GraphState) -> str:
    """Conditional edge: pause for approval or continue to finalize."""
    ws = state["workflow_state"]
    # Check if this run requires approval (set via metadata)
    require_approval = state.get("require_approval", False)
    if require_approval and ws.intermediate.validation_passed:
        return "pause"
    return "continue"


def build_digest_workflow(require_approval: bool = False) -> StateGraph:
    """
    Build and return the digest workflow graph.
    
    Args:
        require_approval: If True, pause after validate_digest for human approval.
    
    Graph structure (without approval):
    
    START -> validate_input -> fetch_trades -> filter_aggregate 
          -> draft_digest -> validate_digest -> finalize -> END
    
    Graph structure (with approval):
    
    START -> ... -> validate_digest -> await_approval -> (PAUSED)
                                                          |
                                        (resume) -> finalize -> END
    """
    workflow = StateGraph(GraphState)
    
    # Add nodes
    workflow.add_node("validate_input", validate_input)
    workflow.add_node("fetch_trades", fetch_trades)
    workflow.add_node("filter_aggregate", filter_aggregate)
    workflow.add_node("draft_digest", draft_digest)
    workflow.add_node("validate_digest", validate_digest)
    workflow.add_node("finalize", finalize)
    
    if require_approval:
        workflow.add_node("await_approval", await_approval)
    
    # Add edges
    workflow.add_edge(START, "validate_input")
    workflow.add_conditional_edges(
        "validate_input",
        should_continue_after_validation,
        {"continue": "fetch_trades", "end": END},
    )
    workflow.add_edge("fetch_trades", "filter_aggregate")
    workflow.add_edge("filter_aggregate", "draft_digest")
    workflow.add_edge("draft_digest", "validate_digest")
    
    if require_approval:
        # After validation, pause for approval
        workflow.add_edge("validate_digest", "await_approval")
        # await_approval goes to END (workflow pauses here)
        workflow.add_edge("await_approval", END)
    else:
        workflow.add_edge("validate_digest", "finalize")
        workflow.add_edge("finalize", END)
    
    return workflow


def build_resume_workflow() -> StateGraph:
    """
    Build a workflow for resuming from await_approval.
    
    Only runs the finalize node.
    """
    workflow = StateGraph(GraphState)
    
    workflow.add_node("finalize", finalize)
    workflow.add_edge(START, "finalize")
    workflow.add_edge("finalize", END)
    
    return workflow


# =============================================================================
# RUNNER FUNCTIONS
# =============================================================================

def run_digest_workflow(request: DigestRequest) -> tuple[WorkflowState, list[WorkflowEvent]]:
    """
    Execute the digest workflow with the given request.
    
    Args:
        request: The digest request parameters
        
    Returns:
        Tuple of (final_state, events)
    """
    # Initialize state
    initial_state = WorkflowState(
        status="pending",
        input=request,
    )
    
    graph_state: GraphState = {
        "workflow_state": initial_state,
        "events": [],
    }
    
    # Build and compile the workflow
    workflow = build_digest_workflow(require_approval=False)
    app = workflow.compile()
    
    # Run the workflow
    final_state = app.invoke(graph_state)
    
    return final_state["workflow_state"], final_state["events"]


def run_digest_workflow_with_approval(
    request: DigestRequest,
    require_approval: bool = False,
) -> tuple[WorkflowState, list[WorkflowEvent]]:
    """
    Execute the digest workflow with optional approval step.
    
    Args:
        request: The digest request parameters
        require_approval: If True, pause after validation for human approval
        
    Returns:
        Tuple of (final_state, events)
    """
    initial_state = WorkflowState(
        status="pending",
        input=request,
    )
    
    graph_state: GraphState = {
        "workflow_state": initial_state,
        "events": [],
        "require_approval": require_approval,
    }
    
    workflow = build_digest_workflow(require_approval=require_approval)
    app = workflow.compile()
    
    final_state = app.invoke(graph_state)
    
    return final_state["workflow_state"], final_state["events"]


def resume_workflow(state: WorkflowState) -> tuple[WorkflowState, list[WorkflowEvent]]:
    """
    Resume a paused workflow from the await_approval point.
    
    Args:
        state: The paused workflow state (must have pending_approval=False)
        
    Returns:
        Tuple of (final_state, new_events)
    """
    from src.workflows.events import create_workflow_event
    
    if state.status != "paused":
        raise ValueError(f"Cannot resume workflow with status: {state.status}")
    
    if state.pending_approval:
        raise ValueError("Workflow must be approved before resuming")
    
    # Create resume event
    resume_event = create_workflow_event(
        run_id=state.run_id,
        event_type="workflow_resumed",
        payload={
            "resumed_from": state.paused_at_node,
            "approved_by": state.approved_by,
        },
    )
    
    # Update state for resume
    state.status = "running"
    state.paused_at_node = None
    state.updated_at = datetime.utcnow()
    
    graph_state: GraphState = {
        "workflow_state": state,
        "events": [resume_event],
    }
    
    # Build and run the resume workflow (just finalize)
    workflow = build_resume_workflow()
    app = workflow.compile()
    
    final_state = app.invoke(graph_state)
    
    return final_state["workflow_state"], final_state["events"]


# =============================================================================
# EXAMPLE USAGE
# =============================================================================
if __name__ == "__main__":
    from datetime import date
    
    request = DigestRequest(
        start_date=date(2024, 1, 15),
        end_date=date(2024, 1, 20),
        currencies=["USD"],
    )
    
    print(f"Running workflow for: {request.start_date} to {request.end_date}")
    print(f"Filters: currencies={request.currencies}")
    print("-" * 50)
    
    final_state, events = run_digest_workflow(request)
    
    print(f"\nFinal status: {final_state.status}")
    print(f"Trade count: {len(final_state.intermediate.filtered_trades)}")
    print(f"Events emitted: {len(events)}")
    
    print("\nEvent timeline:")
    for evt in events:
        print(f"  {evt.node_name or 'workflow'}: {evt.event_type}")
