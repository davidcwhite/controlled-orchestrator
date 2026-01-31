"""
Workflow replay for determinism verification.

Replay mode re-runs a workflow using stored inputs and verifies
that deterministic nodes produce identical outputs.

Key concepts:
- Deterministic nodes: validate_input, filter_aggregate, validate_digest
- Non-deterministic nodes: draft_digest (if using LLM), fetch_trades (if using live API)
- Replay stubs: replace non-deterministic nodes with stored outputs
"""

from datetime import datetime
from typing import Callable, Optional
from dataclasses import dataclass

from src.workflows.state import WorkflowState, DigestRequest
from src.workflows.events import WorkflowEvent
from src.persistence.repository import WorkflowRepository
from src.persistence.event_store import SQLiteEventStore


@dataclass
class ReplayResult:
    """Result of a replay verification."""
    
    run_id: str
    original_run_id: str
    success: bool
    deterministic_match: bool
    differences: list[str]
    replay_state: WorkflowState
    replay_events: list[WorkflowEvent]


class ReplayRunner:
    """
    Runs workflow replay for determinism verification.
    
    Replays a completed workflow run and compares outputs of
    deterministic nodes to verify they produce identical results.
    """
    
    # Nodes that should produce identical outputs on replay
    DETERMINISTIC_NODES = [
        "validate_input",
        "filter_aggregate",
        "validate_digest",
    ]
    
    # Nodes that may produce different outputs (LLM, external APIs)
    NON_DETERMINISTIC_NODES = [
        "fetch_trades",   # Uses fixture in test, but could be live API
        "draft_digest",   # Could use LLM
        "finalize",       # Depends on upstream nodes
    ]
    
    def __init__(
        self,
        repository: Optional[WorkflowRepository] = None,
        event_store: Optional[SQLiteEventStore] = None,
    ):
        self.repository = repository or WorkflowRepository()
        self.event_store = event_store or SQLiteEventStore()
    
    def replay(
        self,
        original_run_id: str,
        use_fixture_mode: bool = True,
    ) -> ReplayResult:
        """
        Replay a workflow run and verify determinism.
        
        Args:
            original_run_id: ID of the run to replay
            use_fixture_mode: If True, use fixture data for fetch_trades
            
        Returns:
            ReplayResult with comparison details
        """
        # Load original run
        original_state = self.repository.get(original_run_id)
        if original_state is None:
            raise ValueError(f"Run not found: {original_run_id}")
        
        original_events = self.event_store.get_events_for_run(original_run_id)
        
        # Re-run the workflow with same input
        from src.workflows.digest_workflow import run_digest_workflow
        
        replay_state, replay_events = run_digest_workflow(original_state.input)
        
        # Compare deterministic outputs
        differences = self._compare_deterministic_outputs(
            original_state,
            replay_state,
        )
        
        return ReplayResult(
            run_id=replay_state.run_id,
            original_run_id=original_run_id,
            success=replay_state.status == original_state.status,
            deterministic_match=len(differences) == 0,
            differences=differences,
            replay_state=replay_state,
            replay_events=replay_events,
        )
    
    def _compare_deterministic_outputs(
        self,
        original: WorkflowState,
        replay: WorkflowState,
    ) -> list[str]:
        """
        Compare outputs of deterministic nodes.
        
        Returns list of differences found.
        """
        differences = []
        
        # Compare filtered_trades (from filter_aggregate)
        orig_filtered = original.intermediate.filtered_trades
        replay_filtered = replay.intermediate.filtered_trades
        
        if len(orig_filtered) != len(replay_filtered):
            differences.append(
                f"filtered_trades count: {len(orig_filtered)} vs {len(replay_filtered)}"
            )
        else:
            # Compare trade IDs
            orig_ids = {t.trade_id for t in orig_filtered}
            replay_ids = {t.trade_id for t in replay_filtered}
            if orig_ids != replay_ids:
                differences.append(
                    f"filtered_trades IDs differ: {orig_ids ^ replay_ids}"
                )
        
        # Compare aggregations
        orig_aggs = original.intermediate.aggregations
        replay_aggs = replay.intermediate.aggregations
        
        if orig_aggs != replay_aggs:
            differences.append(
                f"aggregations differ: {orig_aggs} vs {replay_aggs}"
            )
        
        # Compare validation results
        if original.intermediate.validation_passed != replay.intermediate.validation_passed:
            differences.append(
                f"validation_passed: {original.intermediate.validation_passed} vs {replay.intermediate.validation_passed}"
            )
        
        if original.intermediate.validation_errors != replay.intermediate.validation_errors:
            differences.append(
                f"validation_errors differ"
            )
        
        return differences


# =============================================================================
# YOUR TURN: Add a method to compare event sequences
# =============================================================================
#
# Add a method to ReplayRunner:
#
#   def compare_event_sequences(
#       self,
#       original_events: list[WorkflowEvent],
#       replay_events: list[WorkflowEvent],
#   ) -> list[str]:
#
# Requirements:
# 1. Compare the sequence of (node_name, event_type) tuples
# 2. Ignore timestamps and event_ids (those will differ)
# 3. Return list of differences
#
# Example difference: "Event 3: original=(fetch_trades, node_started) vs replay=(filter_aggregate, node_started)"


# =============================================================================
# EXAMPLE USAGE
# =============================================================================
if __name__ == "__main__":
    from datetime import date
    from src.workflows.digest_workflow import run_digest_workflow
    
    # First, run a workflow and save it
    request = DigestRequest(
        start_date=date(2024, 1, 15),
        end_date=date(2024, 1, 20),
        currencies=["USD"],
    )
    
    state, events = run_digest_workflow(request)
    
    # Save to database
    repo = WorkflowRepository()
    event_store = SQLiteEventStore()
    
    repo.save(state)
    event_store.append_batch(events)
    
    print(f"Original run: {state.run_id}")
    print(f"Status: {state.status}")
    print(f"Events: {len(events)}")
    
    # Now replay it
    runner = ReplayRunner(repo, event_store)
    result = runner.replay(state.run_id)
    
    print(f"\nReplay run: {result.run_id}")
    print(f"Success: {result.success}")
    print(f"Deterministic match: {result.deterministic_match}")
    if result.differences:
        print(f"Differences: {result.differences}")
