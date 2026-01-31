"""
Streamlit UI for the LLM Orchestrator.

Run with: streamlit run ui/app.py
"""

import sys
from pathlib import Path

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

import streamlit as st
from datetime import date, datetime
from decimal import Decimal

from src.workflows.state import DigestRequest
from src.workflows.digest_workflow import (
    run_digest_workflow_with_approval,
    resume_workflow,
)
from src.persistence.repository import WorkflowRepository
from src.persistence.event_store import SQLiteEventStore
from src.observability.tracing import get_trace_view, format_trace_timeline


# =============================================================================
# PAGE CONFIG
# =============================================================================

st.set_page_config(
    page_title="LLM Orchestrator",
    page_icon="🔄",
    layout="wide",
)


# =============================================================================
# SIDEBAR - NAVIGATION
# =============================================================================

st.sidebar.title("🔄 LLM Orchestrator")
st.sidebar.markdown("---")

page = st.sidebar.radio(
    "Navigate",
    ["Create Run", "View Runs", "Metrics"],
    label_visibility="collapsed",
)


# =============================================================================
# HELPERS
# =============================================================================

@st.cache_resource
def get_repo():
    return WorkflowRepository()


@st.cache_resource
def get_event_store():
    return SQLiteEventStore()


def format_status(status: str) -> str:
    """Format status with emoji."""
    icons = {
        "completed": "✅",
        "failed": "❌",
        "paused": "⏸️",
        "running": "🔄",
        "pending": "⏳",
    }
    return f"{icons.get(status, '❓')} {status}"


# =============================================================================
# PAGE: CREATE RUN
# =============================================================================

def page_create_run():
    st.header("Create Workflow Run")
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("Date Range")
        start_date = st.date_input(
            "Start Date",
            value=date(2024, 1, 15),
            key="start_date",
        )
        end_date = st.date_input(
            "End Date",
            value=date(2024, 1, 20),
            key="end_date",
        )
    
    with col2:
        st.subheader("Filters (Optional)")
        currencies = st.multiselect(
            "Currencies",
            ["USD", "EUR", "GBP", "JPY"],
            key="currencies",
        )
        tickers = st.text_input(
            "Tickers (comma-separated)",
            key="tickers",
        )
        issuers = st.text_input(
            "Issuers (comma-separated)",
            key="issuers",
        )
    
    st.markdown("---")
    
    col1, col2 = st.columns(2)
    
    with col1:
        require_approval = st.checkbox(
            "Require human approval before finalizing",
            value=False,
            key="require_approval",
        )
    
    with col2:
        if st.button("🚀 Create Run", type="primary", use_container_width=True):
            create_workflow_run(
                start_date=start_date,
                end_date=end_date,
                currencies=currencies or None,
                tickers=[t.strip() for t in tickers.split(",") if t.strip()] or None,
                issuers=[i.strip() for i in issuers.split(",") if i.strip()] or None,
                require_approval=require_approval,
            )


def create_workflow_run(
    start_date: date,
    end_date: date,
    currencies: list[str] | None,
    tickers: list[str] | None,
    issuers: list[str] | None,
    require_approval: bool,
):
    """Create and execute a workflow run."""
    with st.spinner("Running workflow..."):
        try:
            request = DigestRequest(
                start_date=start_date,
                end_date=end_date,
                currencies=currencies,
                tickers=tickers,
                issuers=issuers,
            )
            
            state, events = run_digest_workflow_with_approval(
                request=request,
                require_approval=require_approval,
            )
            
            # Persist
            repo = get_repo()
            event_store = get_event_store()
            repo.save(state)
            event_store.append_batch(events)
            
            if state.status == "completed":
                st.success(f"Workflow completed! Run ID: `{state.run_id}`")
            elif state.status == "paused":
                st.warning(f"Workflow paused for approval. Run ID: `{state.run_id}`")
            else:
                st.info(f"Workflow status: {state.status}. Run ID: `{state.run_id}`")
            
            # Show results
            display_run_results(state)
            
        except Exception as e:
            st.error(f"Workflow failed: {e}")


def display_run_results(state):
    """Display the results of a workflow run."""
    st.markdown("---")
    st.subheader("Results")
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        st.metric("Status", format_status(state.status))
    
    with col2:
        trade_count = len(state.intermediate.filtered_trades) if state.intermediate else 0
        st.metric("Trades", trade_count)
    
    with col3:
        if state.output:
            st.metric("Total Notional", f"${state.output.total_notional:,.2f}")
        elif state.intermediate and state.intermediate.draft_digest:
            st.metric("Total Notional", f"${state.intermediate.draft_digest.total_notional:,.2f}")
    
    # Show digest preview
    if state.output:
        st.subheader("Generated Digest")
        st.markdown(f"**Subject:** {state.output.subject}")
        with st.expander("Email Body", expanded=True):
            st.markdown(state.output.body_text)
    elif state.intermediate and state.intermediate.draft_digest:
        st.subheader("Draft Digest (Pending Approval)")
        st.markdown(f"**Subject:** {state.intermediate.draft_digest.subject}")
        with st.expander("Email Body", expanded=True):
            st.markdown(state.intermediate.draft_digest.body_text)


# =============================================================================
# PAGE: VIEW RUNS
# =============================================================================

def page_view_runs():
    st.header("Workflow Runs")
    
    repo = get_repo()
    event_store = get_event_store()
    
    # Filters
    col1, col2 = st.columns([2, 1])
    with col1:
        status_filter = st.selectbox(
            "Filter by status",
            ["All", "completed", "paused", "failed", "running"],
        )
    with col2:
        if st.button("🔄 Refresh"):
            st.cache_resource.clear()
            st.rerun()
    
    # Get runs
    status = None if status_filter == "All" else status_filter
    runs = repo.list_runs(status=status, limit=50)
    
    if not runs:
        st.info("No workflow runs found.")
        return
    
    # Display runs
    for run in runs:
        with st.expander(
            f"{format_status(run.status)} `{run.run_id[:8]}...` — {run.created_at.strftime('%Y-%m-%d %H:%M')}",
            expanded=False,
        ):
            display_run_detail(run, repo, event_store)


def display_run_detail(state, repo, event_store):
    """Display details of a single run."""
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.markdown(f"**Run ID:** `{state.run_id}`")
    with col2:
        st.markdown(f"**Status:** {format_status(state.status)}")
    with col3:
        trade_count = len(state.intermediate.filtered_trades) if state.intermediate else 0
        st.markdown(f"**Trades:** {trade_count}")
    with col4:
        st.markdown(f"**Created:** {state.created_at.strftime('%H:%M:%S')}")
    
    # Show approval controls for paused runs
    if state.status == "paused" and state.pending_approval:
        st.markdown("---")
        st.subheader("⏸️ Awaiting Approval")
        
        col1, col2 = st.columns(2)
        
        with col1:
            approver = st.text_input("Your name", key=f"approver_{state.run_id}")
            notes = st.text_area("Notes (optional)", key=f"notes_{state.run_id}")
        
        with col2:
            if st.button("✅ Approve & Resume", key=f"approve_{state.run_id}", type="primary"):
                if not approver:
                    st.error("Please enter your name")
                else:
                    approve_and_resume(state, approver, notes, repo, event_store)
    
    # Show digest
    if state.output:
        with st.expander("📧 Generated Digest"):
            st.markdown(f"**Subject:** {state.output.subject}")
            st.markdown(state.output.body_text)
    elif state.intermediate and state.intermediate.draft_digest:
        with st.expander("📝 Draft Digest"):
            st.markdown(f"**Subject:** {state.intermediate.draft_digest.subject}")
            st.markdown(state.intermediate.draft_digest.body_text)
    
    # Show trace
    with st.expander("📊 Execution Trace"):
        trace = get_trace_view(state.run_id, event_store)
        st.code(format_trace_timeline(trace), language=None)


def approve_and_resume(state, approver, notes, repo, event_store):
    """Approve a paused run and resume it."""
    with st.spinner("Approving and resuming..."):
        try:
            # Update approval
            state.pending_approval = False
            state.approved_by = approver
            state.approved_at = datetime.utcnow()
            state.approval_notes = notes
            
            # Resume workflow
            final_state, new_events = resume_workflow(state)
            
            # Persist
            repo.save(final_state)
            event_store.append_batch(new_events)
            
            st.success("Workflow approved and completed!")
            st.rerun()
            
        except Exception as e:
            st.error(f"Failed to resume: {e}")


# =============================================================================
# PAGE: METRICS
# =============================================================================

def page_metrics():
    st.header("Metrics")
    
    from src.observability.metrics import metrics
    
    all_metrics = metrics.get_all_metrics()
    
    # Counters
    st.subheader("Counters")
    
    col1, col2, col3, col4 = st.columns(4)
    
    counters = all_metrics["counters"]
    with col1:
        st.metric("Total Runs", counters["workflow_runs_total"])
    with col2:
        st.metric("Completed", counters["workflow_runs_completed"])
    with col3:
        st.metric("Failed", counters["workflow_runs_failed"])
    with col4:
        st.metric("Paused", counters["workflow_runs_paused"])
    
    # Histograms
    st.subheader("Performance")
    
    histograms = all_metrics["histograms"]
    
    col1, col2 = st.columns(2)
    
    with col1:
        wf = histograms["workflow_duration_ms"]
        st.markdown("**Workflow Duration (ms)**")
        if wf["count"] > 0:
            st.markdown(f"- Count: {wf['count']}")
            st.markdown(f"- Avg: {wf['avg']:.1f}ms")
            st.markdown(f"- Min: {wf['min']}ms")
            st.markdown(f"- Max: {wf['max']}ms")
        else:
            st.markdown("_No data yet_")
    
    with col2:
        nd = histograms["node_duration_ms"]
        st.markdown("**Node Duration (ms)**")
        if nd["count"] > 0:
            st.markdown(f"- Count: {nd['count']}")
            st.markdown(f"- Avg: {nd['avg']:.1f}ms")
            st.markdown(f"- Min: {nd['min']}ms")
            st.markdown(f"- Max: {nd['max']}ms")
        else:
            st.markdown("_No data yet_")
    
    # Per-node breakdown
    if all_metrics["per_node"]:
        st.subheader("Per-Node Timing")
        for node, stats in all_metrics["per_node"].items():
            st.markdown(f"**{node}**: {stats['avg_ms']:.1f}ms avg ({stats['count']} calls)")
    
    st.markdown("---")
    st.caption(f"Collected at: {all_metrics['collected_at']}")


# =============================================================================
# MAIN
# =============================================================================

if page == "Create Run":
    page_create_run()
elif page == "View Runs":
    page_view_runs()
elif page == "Metrics":
    page_metrics()
