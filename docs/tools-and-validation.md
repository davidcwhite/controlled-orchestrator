# Tools and Validation (M3)

## Overview

The tools layer provides deterministic, pure functions that workflow nodes delegate to. This separation enables:

1. **Independent testing** — 41 tests for tools alone
2. **Replay verification** — Same input always produces same output
3. **Clear audit trail** — Easy to see what logic was applied

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    WORKFLOW NODES                           │
│  (filter_aggregate, validate_digest)                        │
└─────────────────────────┬───────────────────────────────────┘
                          │ delegates to
                          ▼
┌─────────────────────────────────────────────────────────────┐
│                    TOOLS LAYER                              │
│  ┌──────────────────┐    ┌──────────────────┐               │
│  │  calculations.py │    │   validators.py  │               │
│  │  Pure functions  │    │  Policy gates    │               │
│  └──────────────────┘    └──────────────────┘               │
└─────────────────────────────────────────────────────────────┘
```

## Calculations Module

**File:** `src/tools/calculations.py`

All functions are **pure** — no side effects, no external calls.

### Available Functions

| Function | Description |
|----------|-------------|
| `calculate_total_notional(trades)` | Sum of all notional values |
| `calculate_net_notional(trades)` | Buys minus sells |
| `aggregate_by_field(trades, field)` | Group + sum by ticker/currency/issuer/side |
| `calculate_trade_summary(trades)` | Comprehensive statistics |
| `filter_trades(trades, ...)` | Multi-criteria filtering |
| `sort_trades(trades, by, descending)` | Sorted copy |

### Usage Example

```python
from src.tools.calculations import filter_trades, aggregate_by_field

# Filter trades
filtered = filter_trades(
    trades,
    currencies=["USD"],
    min_notional=Decimal("100000"),
)

# Aggregate
by_issuer = aggregate_by_field(filtered, "issuer")
# {"Apple Inc": Decimal("1500000"), "Microsoft Corp": Decimal("2000000")}
```

## Validators Module

**File:** `src/tools/validators.py`

Validators return structured results with errors and warnings.

### ValidationResult

```python
@dataclass
class ValidationResult:
    valid: bool
    errors: list[str]      # Blocking issues
    warnings: list[str]    # Non-blocking issues
    
    def merge(self, other: ValidationResult) -> ValidationResult:
        # Combine results
```

### Validation Layers

| Layer | Function | What It Checks |
|-------|----------|----------------|
| **Schema** | `validate_digest_schema` | Required fields, types, ranges |
| **Schema** | `validate_trades_schema` | Trade structure validity |
| **Content** | `validate_forbidden_content` | Forbidden words/phrases |
| **Content** | `validate_no_pii` | Email, phone, SSN patterns |
| **Business** | `validate_trade_count_matches` | Count consistency |
| **Business** | `validate_notional_matches` | Sum consistency |
| **Business** | `validate_subject_format` | Length, prefix requirements |

### Composite Validator

```python
from src.tools.validators import validate_digest_full

result = validate_digest_full(
    digest=my_digest,
    trades=my_trades,
    forbidden_words=["confidential", "internal only"],
)

if result.valid:
    print("All validations passed")
else:
    print(f"Errors: {result.errors}")
    print(f"Warnings: {result.warnings}")
```

## Forbidden Content

Default forbidden words (configurable):

- `confidential`
- `internal only`
- `do not distribute`
- `draft`
- `preliminary`
- `not for release`

## PII Detection

Patterns checked:

| Pattern | Type | Result |
|---------|------|--------|
| `user@example.com` | Email | Warning |
| `123-456-7890` | Phone | Warning |
| `123-45-6789` | SSN | **Error** |

## Integration with Workflow

The workflow nodes call tools and use results:

```python
# In filter_aggregate node
from src.tools.calculations import filter_trades, aggregate_by_field

trades = filter_trades(
    ws.intermediate.raw_trades,
    tickers=ws.input.tickers,
    currencies=ws.input.currencies,
)
```

```python
# In validate_digest node
from src.tools.validators import validate_digest_full

result = validate_digest_full(
    digest=ws.intermediate.draft_digest,
    trades=ws.intermediate.filtered_trades,
)
ws.intermediate.validation_errors = result.errors
ws.intermediate.validation_passed = result.valid
```

## Testing

Run tool tests:

```bash
python -m pytest tests/test_tools.py -v
```

41 tests covering:
- Calculation correctness
- Edge cases (empty lists, single items)
- Validation logic
- Determinism verification
