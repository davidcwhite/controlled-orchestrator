# LLM Orchestrator

A production-credible workflow engine for LLM-powered pipelines. Built with explicit state management, deterministic replay, tool isolation, and audit logs.

## Overview

This is **not a chatbot**. It's a stateful workflow engine where:
- The LLM is a **tool**, not the controller
- Control flow is **coded and testable**
- Every step emits **structured audit events**
- Human-in-the-loop is a **first-class feature**

## Quick Start

```bash
# Setup
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,all]"

# Run tests
pytest tests/ -v

# Start API
uvicorn src.api.app:app --reload

# Start UI (optional)
streamlit run ui/app.py
```

- API available at http://localhost:8000 (docs at `/docs`)
- UI available at http://localhost:8501

### LLM Configuration

Set your OpenAI API key to use GPT-4o for digest generation:
```bash
export OPENAI_API_KEY=sk-your-key-here
```

Without an API key, the system uses a mock LLM (great for testing).

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                        FastAPI                              │
│  POST /runs  GET /runs/{id}  POST /approve  POST /resume   │
└────────────────────────────┬────────────────────────────────┘
                             │
┌────────────────────────────▼────────────────────────────────┐
│                    Workflow Engine                          │
│  validate → fetch → filter → draft → validate → finalize   │
└────────────────────────────┬────────────────────────────────┘
                             │
┌─────────────┬──────────────┴──────────────┬─────────────────┐
│   Tools     │      Persistence            │  Observability  │
│ (pure fns)  │  (SQLite + Events)          │ (logs/metrics)  │
└─────────────┴─────────────────────────────┴─────────────────┘
```

## Features

| Feature | Description |
|---------|-------------|
| **Stateful Workflows** | Pydantic models for explicit state |
| **Event Sourcing** | Every step emits audit events |
| **Deterministic Replay** | Reproduce runs from stored events |
| **Tool Isolation** | Pure calculation functions, unit tested |
| **Human-in-the-Loop** | Pause, review, edit, approve, resume |
| **Observability** | Structured logs, metrics, trace views |

## Canonical Workflow: Bond Trades Digest

The implemented workflow builds an email-ready digest from trade data:

1. **Validate Input** — Check date range and filters
2. **Fetch Trades** — Get trades from API (mock adapter)
3. **Filter & Aggregate** — Apply filters, calculate totals
4. **Draft Digest** — Generate email content
5. **Validate Digest** — Schema + policy checks
6. **Finalize** — Produce final output

With optional **human approval** between validate and finalize.

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/runs` | POST | Create a workflow run |
| `/runs` | GET | List runs (filter by status) |
| `/runs/{id}` | GET | Get run details |
| `/runs/{id}/approve` | POST | Approve a paused run |
| `/runs/{id}/resume` | POST | Resume after approval |
| `/runs/{id}/events` | GET | Get event timeline |
| `/runs/{id}/trace` | GET | Get trace view |
| `/metrics` | GET | Get application metrics |

## Project Structure

```
src/
├── api/           # FastAPI routes and app
├── workflows/     # State models, events, workflow graph
├── tools/         # Pure calculation and validation functions
├── adapters/      # External integrations (trade API, LLM)
├── persistence/   # SQLite storage, event store, replay
└── observability/ # Logging, metrics, tracing

ui/                # Streamlit web interface
tests/             # 145 tests covering all components
docs/              # Architecture and design docs
fixtures/          # Stable test data
```

## Documentation

- [Architecture](docs/architecture.md) — System design and milestones
- [State Model](docs/state-model.md) — Workflow state and transitions
- [Replay & Audit](docs/replay-and-audit.md) — Event sourcing and replay
- [Tools & Validation](docs/tools-and-validation.md) — Pure functions and policy
- [Human-in-the-Loop](docs/human-in-the-loop.md) — Approval workflow
- [Observability](docs/observability.md) — Logs, metrics, traces

## Requirements

- Python 3.11+
- Dependencies: FastAPI, Pydantic, LangGraph, SQLite

## License

MIT
