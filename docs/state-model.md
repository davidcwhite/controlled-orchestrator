# State Model

## Overview

The workflow state is structured into distinct sections to separate concerns and make replay/debugging easier.

**File:** `src/workflows/state.py`

## State Hierarchy

```
WorkflowState
├── run_id: str (UUID)
├── status: pending | running | paused | completed | failed
├── current_node: Optional[str]
├── input: DigestRequest
│   ├── start_date: date
│   ├── end_date: date
│   ├── tickers: Optional[list[str]]
│   ├── currencies: Optional[list[str]]
│   └── issuers: Optional[list[str]]
├── intermediate: IntermediateState
│   ├── raw_trades: list[Trade]
│   ├── filtered_trades: list[Trade]
│   ├── aggregations: dict
│   ├── draft_digest: Optional[DigestOutput]
│   ├── validation_errors: list[str]
│   └── validation_passed: bool
├── output: Optional[DigestOutput]
│   ├── subject: str
│   ├── body_html: str
│   ├── body_text: str
│   ├── trade_count: int
│   ├── total_notional: Decimal
│   └── generated_at: datetime
├── error_message: Optional[str]
├── created_at: datetime
└── updated_at: datetime
```

## Trade Model

Represents a single bond trade from the source system:

| Field | Type | Description |
|-------|------|-------------|
| trade_id | str | Unique identifier |
| trade_date | date | When the trade occurred |
| ticker | str | Bond ticker symbol |
| currency | str | Trade currency (USD, EUR, etc.) |
| issuer | str | Bond issuer name |
| notional | Decimal | Trade amount |
| side | BUY \| SELL | Trade direction |

## Workflow Status Transitions

```
pending ──start──▶ running ──success──▶ completed
                      │
                      ├──error──▶ failed
                      │
                      └──pause──▶ paused ──resume──▶ running
```

## Determinism Boundaries

| Node | Deterministic? | Notes |
|------|----------------|-------|
| validate_input | Yes | Pure validation logic |
| fetch_trades | Yes* | *Uses fixtures in test mode |
| filter_aggregate | Yes | Uses `tools/calculations.py` |
| draft_digest | No* | *Currently template; could use LLM |
| validate_digest | Yes | Uses `tools/validators.py` |
| finalize | Yes | Just copies data |

For replay testing, non-deterministic steps can be stubbed.

## State at Each Node

### After validate_input
```python
state.status = "running"
state.current_node = "validate_input"
state.input = DigestRequest(...)  # Validated
```

### After fetch_trades
```python
state.intermediate.raw_trades = [Trade(...), ...]  # From adapter
```

### After filter_aggregate
```python
state.intermediate.filtered_trades = [...]  # Filtered subset
state.intermediate.aggregations = {
    "by_currency": {"USD": "5000000", ...},
    "by_issuer": {"Apple Inc": "1500000", ...},
    "by_side": {"BUY": "4500000", "SELL": "500000"},
}
```

### After draft_digest
```python
state.intermediate.draft_digest = DigestOutput(
    subject="Bond Trades Digest: 2024-01-15 to 2024-01-20",
    body_text="...",
    body_html="...",
    trade_count=6,
    total_notional=Decimal("5000000"),
)
```

### After validate_digest
```python
state.intermediate.validation_passed = True  # or False
state.intermediate.validation_errors = []    # or ["error1", ...]
```

### After finalize
```python
state.status = "completed"  # or "failed"
state.output = state.intermediate.draft_digest  # If valid
```

## JSON Serialization

All state models are Pydantic v2 and serialize cleanly:

```python
state.model_dump_json(indent=2)
```

Decimals are serialized as strings to preserve precision.
