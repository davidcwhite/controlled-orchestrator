# LLM Orchestrator Architecture

## Overview

A stateful workflow engine for running LLM-powered pipelines with:
- **Explicit control flow** — LLM does not decide what happens next
- **Audit events** — every step emits structured JSON for governance
- **Deterministic replay** — rerun workflows with identical outputs (for deterministic nodes)
- **Human-in-the-loop** — first-class support for pause/approve/resume (M4)

## Canonical Workflow: Bond Trades Digest Builder

```
┌─────────────────┐
│ validate_input  │  ← Check request parameters
└────────┬────────┘
         │
┌────────▼────────┐
│  fetch_trades   │  ← Call adapter (fixture or API)
└────────┬────────┘
         │
┌────────▼────────┐
│filter_aggregate │  ← Deterministic: uses tools/calculations.py
└────────┬────────┘
         │
┌────────▼────────┐
│  draft_digest   │  ← Generate email content (template)
└────────┬────────┘
         │
┌────────▼────────┐
│validate_digest  │  ← Policy gates: uses tools/validators.py
└────────┬────────┘
         │
┌────────▼────────┐
│    finalize     │  ← Set final status, copy to output
└─────────────────┘
```

## Project Structure (Actual)

```
llm-orchestrator/
├── .python-version          # pyenv: 3.12
├── .venv/                   # Virtual environment
├── pyproject.toml           # Dependencies + build config
├── data/                    # SQLite database (created at runtime)
│
├── src/
│   ├── adapters/
│   │   └── trade_api.py     # TradeAPIClient (fixture mode)
│   ├── api/                 # FastAPI endpoints (M4+)
│   ├── observability/       # Logging, metrics (M5)
│   ├── persistence/
│   │   ├── database.py      # SQLite connection + schema
│   │   ├── repository.py    # WorkflowState CRUD
│   │   ├── event_store.py   # Event persistence
│   │   └── replay.py        # Replay runner for determinism
│   ├── tools/
│   │   ├── calculations.py  # Pure calculation functions
│   │   └── validators.py    # Policy validation functions
│   └── workflows/
│       ├── state.py         # Pydantic models: WorkflowState, Trade, etc.
│       ├── events.py        # WorkflowEvent + factories
│       └── digest_workflow.py  # LangGraph workflow definition
│
├── tests/
│   ├── test_state.py        # State model tests
│   ├── test_events.py       # Event model tests
│   ├── test_workflow.py     # Workflow integration tests
│   ├── test_persistence.py  # Repository + event store tests
│   └── test_tools.py        # Calculation + validator tests
│
├── fixtures/
│   └── trades.json          # 10 stable test trades
│
└── docs/
    ├── architecture.md      # This file
    ├── state-model.md       # State hierarchy docs
    └── replay-and-audit.md  # Persistence + replay docs
```

## Milestones

| Milestone | Description | Status | Tests |
|-----------|-------------|--------|-------|
| M0 | Scaffolding + state model | ✅ Complete | 19 |
| M1 | Workflow execution (coded control flow) | ✅ Complete | 10 |
| M2 | Persistence + replay | ✅ Complete | 15 |
| M3 | Tool isolation + policy gates | ✅ Complete | 41 |
| M4 | Human-in-the-loop | ✅ Complete | 17 |
| M5 | Observability | ✅ Complete | 25 |

**Total tests: 127 passing**

## Development Approach

**Test-Driven Development (TDD)**:
1. Write failing test first
2. Implement minimum code to pass
3. Refactor

Run tests: `python -m pytest tests/ -v`

## Key Design Decisions

### State Model (M0)
- **Nested sections**: `input`, `intermediate`, `output` keep concerns separate
- **Decimal for money**: Avoids float precision issues
- **Explicit status enum**: `pending | running | paused | completed | failed`

### Event Model (M0)
- **Event types**: Workflow-level (`workflow_started`) vs node-level (`node_started`)
- **Correlation IDs**: For distributed tracing across systems
- **Payload flexibility**: Dict allows event-specific data without schema explosion

### Workflow Graph (M1)
- **LangGraph**: Provides typed state graph with conditional edges
- **Thin nodes**: Orchestration only, delegate logic to tools layer
- **Event emission**: Every node emits start/complete/fail events

### Persistence (M2)
- **SQLite**: Simple, file-based, good for development
- **Append-only events**: Immutable audit trail
- **Replay verification**: Re-run and compare deterministic outputs

### Tool Isolation (M3)
- **Pure functions**: No side effects, deterministic
- **Layered validation**: Schema → Content → Business rules
- **Structured results**: `ValidationResult(valid, errors, warnings)`

## Running the Workflow

```python
from datetime import date
from src.workflows.state import DigestRequest
from src.workflows.digest_workflow import run_digest_workflow

request = DigestRequest(
    start_date=date(2024, 1, 15),
    end_date=date(2024, 1, 20),
    currencies=["USD"],
)

state, events = run_digest_workflow(request)
print(f"Status: {state.status}")
print(f"Trades: {len(state.intermediate.filtered_trades)}")
print(f"Events: {len(events)}")
```

## Saving a Run

```python
from src.persistence.repository import WorkflowRepository
from src.persistence.event_store import SQLiteEventStore

repo = WorkflowRepository()
event_store = SQLiteEventStore()

repo.save(state)
event_store.append_batch(events)
```
