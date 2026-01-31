"""
Workflow state models for the Bond Trades Digest Builder.

This file defines the core state that flows through the workflow.
Extend the TODOs as you build out the system.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional
from pydantic import BaseModel, Field
import uuid


# =============================================================================
# TRADE MODEL
# =============================================================================
# This represents a single bond trade from the source system.
# Extend with more fields as needed (settlement_date, counterparty, etc.)

class Trade(BaseModel):
    """A single bond trade record."""
    
    trade_id: str
    trade_date: date
    ticker: str
    currency: str
    issuer: str
    notional: Decimal
    side: Literal["BUY", "SELL"]
    
    # TODO: Add more fields as needed:
    # price: Decimal
    # yield_pct: Optional[Decimal] = None
    # settlement_date: Optional[date] = None
    # counterparty: Optional[str] = None


# =============================================================================
# INPUT MODEL
# =============================================================================
# What the user provides when requesting a digest.

class DigestRequest(BaseModel):
    """Input parameters for generating a bond trades digest."""
    
    start_date: date
    end_date: date
    
    # Filters - None means "include all"
    tickers: Optional[list[str]] = None
    currencies: Optional[list[str]] = None
    issuers: Optional[list[str]] = None
    
    # TODO: Add more filter options:
    # min_notional: Optional[Decimal] = None
    # sides: Optional[list[Literal["BUY", "SELL"]]] = None


# =============================================================================
# OUTPUT MODEL
# =============================================================================
# The final digest ready to be sent.

class DigestOutput(BaseModel):
    """The generated email-ready digest."""
    
    subject: str
    body_html: str
    body_text: str
    
    # Summary stats
    trade_count: int
    total_notional: Decimal
    
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    
    # TODO: Add more output fields:
    # currencies_breakdown: dict[str, Decimal] = Field(default_factory=dict)
    # top_issuers: list[str] = Field(default_factory=list)


# =============================================================================
# INTERMEDIATE STATE
# =============================================================================
# Data accumulated as the workflow progresses through nodes.

class IntermediateState(BaseModel):
    """Intermediate data between workflow nodes."""
    
    # Populated by fetch_trades node
    raw_trades: list[Trade] = Field(default_factory=list)
    
    # Populated by filter_aggregate node
    filtered_trades: list[Trade] = Field(default_factory=list)
    aggregations: dict = Field(default_factory=dict)
    # Example aggregations structure:
    # {
    #     "by_currency": {"USD": 1000000, "EUR": 500000},
    #     "by_issuer": {"AAPL": 750000, "MSFT": 250000},
    #     "by_side": {"BUY": 800000, "SELL": 700000}
    # }
    
    # Populated by draft_digest node
    draft_digest: Optional[DigestOutput] = None
    
    # Populated by validate_digest node
    validation_errors: list[str] = Field(default_factory=list)
    validation_passed: bool = False


# =============================================================================
# WORKFLOW STATE
# =============================================================================
# The complete state object that flows through the entire workflow.

# All possible workflow statuses
WorkflowStatus = Literal[
    "pending",      # Created but not started
    "running",      # Currently executing
    "paused",       # Waiting for human approval (M4)
    "completed",    # Successfully finished
    "failed",       # Error occurred
]


class WorkflowState(BaseModel):
    """Complete state for a single workflow run."""
    
    # Identity
    run_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    
    # Lifecycle
    status: WorkflowStatus = "pending"
    current_node: Optional[str] = None  # Which node is/was executing
    
    # Nested state sections
    input: Optional[DigestRequest] = None
    intermediate: IntermediateState = Field(default_factory=IntermediateState)
    output: Optional[DigestOutput] = None
    
    # Error tracking
    error_message: Optional[str] = None
    
    # Timestamps
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    
    # Human-in-the-loop (M4)
    paused_at_node: Optional[str] = None           # Which node triggered the pause
    pending_approval: bool = False                  # Is approval required to continue?
    approval_requested_at: Optional[datetime] = None  # When was approval requested?
    approved_by: Optional[str] = None               # Who approved (user ID or name)
    approved_at: Optional[datetime] = None          # When was it approved?
    approval_notes: Optional[str] = None            # Optional notes from approver


# =============================================================================
# EXAMPLE USAGE (delete this section later)
# =============================================================================
if __name__ == "__main__":
    # Quick test - run with: python -m src.workflows.state
    
    request = DigestRequest(
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 31),
        currencies=["USD", "EUR"],
    )
    
    state = WorkflowState(
        status="running",
        input=request,
    )
    
    print(f"Run ID: {state.run_id}")
    print(f"Status: {state.status}")
    print(f"Input: {state.input}")
    print(f"State JSON:\n{state.model_dump_json(indent=2)}")
