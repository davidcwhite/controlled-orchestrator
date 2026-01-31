# Replay and Audit

## Overview

The persistence layer provides:
1. **Workflow state storage** — save/load complete run state
2. **Event audit trail** — append-only log of all workflow events
3. **Replay verification** — re-run workflows to verify determinism

## Database Schema

SQLite database with two tables:

### workflow_runs

| Column | Type | Description |
|--------|------|-------------|
| run_id | TEXT PK | Unique run identifier (UUID) |
| status | TEXT | pending, running, paused, completed, failed |
| current_node | TEXT | Last executing node |
| input_json | TEXT | Serialized DigestRequest |
| intermediate_json | TEXT | Serialized IntermediateState |
| output_json | TEXT | Serialized DigestOutput |
| error_message | TEXT | Error details if failed |
| created_at | TEXT | ISO timestamp |
| updated_at | TEXT | ISO timestamp |

### workflow_events

| Column | Type | Description |
|--------|------|-------------|
| event_id | TEXT PK | Unique event identifier (UUID) |
| run_id | TEXT FK | Links to workflow_runs |
| event_type | TEXT | node_started, node_completed, etc. |
| node_name | TEXT | Which node emitted this |
| timestamp | TEXT | ISO timestamp |
| duration_ms | INTEGER | Execution time (for completed events) |
| payload_json | TEXT | Event-specific data |
| correlation_id | TEXT | For distributed tracing |
| parent_event_id | TEXT | Links related events |

## Determinism Boundaries

### Deterministic Nodes
These produce identical outputs for identical inputs:
- `validate_input` — pure validation logic
- `filter_aggregate` — filtering and math operations
- `validate_digest` — rule-based checks

### Non-Deterministic Nodes
These may produce different outputs:
- `fetch_trades` — may call live API (uses fixtures in test mode)
- `draft_digest` — may use LLM (uses template in current implementation)
- `finalize` — depends on upstream nodes

## Replay Verification

The `ReplayRunner` class re-runs a workflow and compares outputs:

```python
from src.persistence.replay import ReplayRunner

runner = ReplayRunner()
result = runner.replay(original_run_id)

print(result.success)              # Did replay complete?
print(result.deterministic_match)  # Did deterministic nodes match?
print(result.differences)          # What differed?
```

### What Gets Compared

1. **filtered_trades** — count and trade IDs
2. **aggregations** — by_currency, by_issuer, by_side
3. **validation_passed** — boolean result
4. **validation_errors** — list of errors

### Replay Modes

| Mode | Description |
|------|-------------|
| Fixture mode | Uses `fixtures/trades.json` for deterministic fetch |
| Stub mode | (future) Replace LLM calls with stored outputs |

## Audit Considerations

### What We Store
- Input parameters (date ranges, filters)
- Execution timestamps and durations
- Node outcomes (success/failure)
- Aggregated statistics

### What We Don't Store (for security)
- Raw trade data in events (stored in intermediate state, could be redacted)
- Credentials or API keys
- PII (none in current model, but watch for future additions)

### Retention
- Events are append-only (never modified)
- Consider adding a retention policy for production
- Archive old runs rather than delete

## Usage Examples

### Save a completed workflow

```python
from src.persistence.repository import WorkflowRepository
from src.persistence.event_store import SQLiteEventStore
from src.workflows.digest_workflow import run_digest_workflow

# Run workflow
state, events = run_digest_workflow(request)

# Persist
repo = WorkflowRepository()
event_store = SQLiteEventStore()

repo.save(state)
event_store.append_batch(events)
```

### Query runs by status

```python
repo = WorkflowRepository()

failed_runs = repo.list_runs(status="failed")
for run in failed_runs:
    print(f"{run.run_id}: {run.error_message}")
```

### View event timeline

```python
event_store = SQLiteEventStore()

events = event_store.get_events_for_run(run_id)
for e in events:
    print(f"{e.timestamp}: {e.node_name} - {e.event_type}")
```
