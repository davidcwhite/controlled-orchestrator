# Observability (M5)

## Overview

Observability provides visibility into workflow execution through three pillars:

1. **Structured Logging** — JSON logs with correlation IDs
2. **Metrics** — Counters and histograms for performance tracking
3. **Tracing** — Timeline views of workflow execution

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     Workflow Execution                       │
└────────────────────┬───────────────────────────────────────┘
                     │
     ┌───────────────┼───────────────┐
     │               │               │
     ▼               ▼               ▼
┌─────────┐    ┌──────────┐    ┌──────────┐
│ Logging │    │ Metrics  │    │ Tracing  │
│  (JSON) │    │(Counters)│    │(Timeline)│
└────┬────┘    └────┬─────┘    └────┬─────┘
     │              │               │
     ▼              ▼               ▼
  stdout       GET /metrics    GET /trace
```

## 1. Structured Logging

### Configuration

```python
from src.observability.logging import configure_logging

# JSON output (production)
configure_logging(level="INFO", json_output=True)

# Human-readable (development)
configure_logging(level="DEBUG", json_output=False)
```

### Usage

```python
from src.observability.logging import get_logger, set_context

logger = get_logger("orchestrator.workflow")

# Set correlation context
set_context(run_id="abc-123", node_name="fetch_trades")

# Log with extra fields
logger.info("Trades fetched", extra={"count": 42, "latency_ms": 55})
```

### Output Format

```json
{
  "timestamp": "2024-01-15T10:30:00.000Z",
  "level": "INFO",
  "logger": "orchestrator.workflow",
  "message": "Trades fetched",
  "run_id": "abc-123",
  "node": "fetch_trades",
  "count": 42,
  "latency_ms": 55
}
```

### Convenience Functions

```python
from src.observability.logging import (
    log_node_start,
    log_node_complete,
    log_node_error,
    log_workflow_start,
    log_workflow_complete,
)

# These automatically set context and structure
log_node_start(logger, "fetch_trades", run_id)
log_node_complete(logger, "fetch_trades", run_id, latency_ms=55, count=42)
```

## 2. Metrics

### Available Metrics

| Metric | Type | Description |
|--------|------|-------------|
| `workflow_runs_total` | Counter | Total runs started |
| `workflow_runs_completed` | Counter | Successful completions |
| `workflow_runs_failed` | Counter | Failed runs |
| `workflow_runs_paused` | Counter | Runs paused for HITL |
| `node_executions_total` | Counter | Total node executions |
| `node_failures_total` | Counter | Node failures |
| `validation_errors_total` | Counter | Validation errors |
| `trades_processed_total` | Counter | Trades processed |
| `workflow_duration_ms` | Histogram | Workflow duration |
| `node_duration_ms` | Histogram | Node duration |
| `fetch_trades_duration_ms` | Histogram | Trade fetch duration |

### API Endpoint

```bash
GET /metrics

{
  "counters": {
    "workflow_runs_total": 150,
    "workflow_runs_completed": 145,
    "workflow_runs_failed": 5,
    ...
  },
  "histograms": {
    "workflow_duration_ms": {
      "count": 150,
      "sum": 22500,
      "avg": 150,
      "min": 45,
      "max": 890
    },
    ...
  },
  "per_node": {
    "fetch_trades": { "count": 150, "avg_ms": 55, ... },
    "validate_digest": { "count": 148, "avg_ms": 12, ... }
  },
  "collected_at": "2024-01-15T10:30:00.000Z"
}
```

### Usage in Code

```python
from src.observability.metrics import (
    metrics,
    record_workflow_start,
    record_workflow_complete,
    record_node_execution,
    Timer,
)

# Record workflow lifecycle
record_workflow_start(run_id)
record_workflow_complete(run_id, duration_ms=150)

# Record node execution
record_node_execution("fetch_trades", duration_ms=55, success=True)

# Time an operation
with Timer() as t:
    do_something()
print(f"Took {t.elapsed_ms}ms")
```

## 3. Tracing

### Trace View Structure

```python
TraceView:
  run_id: str                  # Workflow run ID
  status: str                  # completed, failed, paused
  started_at: datetime
  completed_at: datetime
  total_duration_ms: int
  spans: list[TraceSpan]       # Individual events
  node_summary: dict           # Per-node timing stats
  event_count: int
  error_count: int
```

### API Endpoint

```bash
GET /runs/{run_id}/trace

{
  "run_id": "abc-123",
  "status": "completed",
  "started_at": "2024-01-15T10:30:00.000Z",
  "completed_at": "2024-01-15T10:30:00.150Z",
  "total_duration_ms": 150,
  "event_count": 14,
  "error_count": 0,
  "node_summary": {
    "validate_input": { "count": 1, "avg_ms": 2, "min_ms": 2, "max_ms": 2 },
    "fetch_trades": { "count": 1, "avg_ms": 55, "min_ms": 55, "max_ms": 55 },
    ...
  },
  "spans": [
    {
      "span_id": "evt-001",
      "node_name": null,
      "event_type": "workflow_started",
      "timestamp": "2024-01-15T10:30:00.000Z",
      "duration_ms": null,
      "status": "ok"
    },
    {
      "span_id": "evt-002",
      "node_name": "validate_input",
      "event_type": "node_started",
      "timestamp": "2024-01-15T10:30:00.001Z",
      "duration_ms": null,
      "status": "pending"
    },
    ...
  ]
}
```

### ASCII Timeline

```python
from src.observability.tracing import get_trace_view, format_trace_timeline

trace = get_trace_view(run_id)
print(format_trace_timeline(trace))
```

Output:
```
Run: abc-123 | Status: completed | Duration: 150ms
────────────────────────────────────────────────────────────
10:30:00.000 │ workflow_started
10:30:00.001 │ ├─ validate_input (started)
10:30:00.003 │ ├─ validate_input (completed, 2ms)
10:30:00.004 │ ├─ fetch_trades (started)
10:30:00.059 │ ├─ fetch_trades (completed, 55ms)
10:30:00.060 │ ├─ filter_aggregate (started)
10:30:00.065 │ ├─ filter_aggregate (completed, 5ms)
...
10:30:00.150 │ workflow_completed
────────────────────────────────────────────────────────────
Events: 14 | Errors: 0

Node Timing:
  validate_input: 2ms avg (1 calls)
  fetch_trades: 55ms avg (1 calls)
  filter_aggregate: 5ms avg (1 calls)
  ...
```

## File Structure

```
src/observability/
├── __init__.py
├── logging.py      # Structured JSON logging
├── metrics.py      # Counters and histograms
└── tracing.py      # Trace view and timeline
```

## Integration Points

### API Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /metrics` | All metrics (counters, histograms) |
| `GET /runs/{id}/trace` | Trace view for a run |
| `GET /runs/{id}/events` | Raw event list |

### Log Aggregation

JSON logs can be shipped to:
- ELK Stack (Elasticsearch, Logstash, Kibana)
- Datadog
- CloudWatch Logs
- Splunk

Filter by `run_id` or `node` to trace specific executions.

### Metrics Export

The `MetricsRegistry` can be extended to export to:
- Prometheus (via `/metrics` endpoint in Prometheus format)
- StatsD
- CloudWatch Metrics

## Design Decisions

### Why JSON Logs?

1. **Structured** — Machine-parseable for aggregation
2. **Correlation** — `run_id` links all logs for a workflow
3. **Context** — `node` field shows which step logged
4. **Extensible** — Add any extra fields

### Why In-Memory Metrics?

1. **Simple** — No external dependencies
2. **Fast** — Thread-safe counters with minimal overhead
3. **Portable** — Works anywhere Python runs
4. **Extensible** — Can add Prometheus exporter later

### Why Trace Views?

1. **Debugging** — See exact execution order and timing
2. **Performance** — Identify slow nodes at a glance
3. **Audit** — Complete record of what happened
4. **Self-service** — Operators can investigate without logs
