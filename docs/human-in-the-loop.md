# Human-in-the-Loop (M4)

## Overview

Human-in-the-loop (HITL) enables workflows to pause for human review and approval before finalizing. This is essential for financial workflows where a human must verify outputs before distribution.

## Architecture

```
┌─────────────────┐
│ validate_digest │
└────────┬────────┘
         │
         │ (if require_approval=True)
         ▼
┌─────────────────┐
│ await_approval  │  ← Workflow PAUSES here
└────────┬────────┘
         │
         │ (status = "paused", pending_approval = True)
         │
         ▼
    [Human Review]
         │
         │ POST /runs/{id}/approve
         │ (pending_approval = False)
         │
         │ POST /runs/{id}/resume
         ▼
┌─────────────────┐
│    finalize     │
└────────┬────────┘
         │
         ▼
      COMPLETED
```

## State Fields

Added to `WorkflowState`:

| Field | Type | Description |
|-------|------|-------------|
| `paused_at_node` | str | Which node triggered the pause |
| `pending_approval` | bool | Is approval required to continue? |
| `approval_requested_at` | datetime | When was approval requested? |
| `approved_by` | str | Who approved (user ID or name) |
| `approved_at` | datetime | When was it approved? |
| `approval_notes` | str | Optional notes from approver |

## API Endpoints

### Create Run with Approval

```bash
POST /runs
{
  "start_date": "2024-01-15",
  "end_date": "2024-01-20",
  "require_approval": true
}

# Response: status = "paused", pending_approval = true
```

### Approve a Run

```bash
POST /runs/{run_id}/approve
{
  "approved_by": "senior_trader",
  "notes": "Reviewed and approved",
  "edited_subject": "APPROVED: Bond Trades Digest"  # Optional edit
}

# Response: pending_approval = false, status still "paused"
```

### Resume a Run

```bash
POST /runs/{run_id}/resume
{}

# Response: status = "completed"
```

### View Events

```bash
GET /runs/{run_id}/events

# Shows timeline including:
# - node_started/completed for each node
# - workflow_resumed after resume
```

## Workflow Functions

### run_digest_workflow_with_approval

```python
from src.workflows.digest_workflow import run_digest_workflow_with_approval

state, events = run_digest_workflow_with_approval(
    request=DigestRequest(...),
    require_approval=True,  # Pause after validate_digest
)

# state.status == "paused"
# state.pending_approval == True
```

### resume_workflow

```python
from src.workflows.digest_workflow import resume_workflow

# After approval via API...
final_state, new_events = resume_workflow(state)

# final_state.status == "completed"
```

## Edit During Approval

Approvers can edit the digest before approval:

```python
# Via API
POST /runs/{run_id}/approve
{
  "approved_by": "editor",
  "edited_subject": "Updated Subject",
  "edited_body_text": "Updated content...",
  "edited_body_html": "<html>...</html>"
}
```

Edits are applied to `state.intermediate.draft_digest` before the workflow resumes.

## Event Trail

HITL adds these events:

| Event Type | Node | Description |
|------------|------|-------------|
| `node_started` | await_approval | Pause initiated |
| `node_completed` | await_approval | Pause recorded |
| `workflow_resumed` | — | Workflow resumed after approval |

## Example Flow

```python
from datetime import date
from src.workflows.state import DigestRequest
from src.workflows.digest_workflow import (
    run_digest_workflow_with_approval,
    resume_workflow,
)

# 1. Start workflow requiring approval
request = DigestRequest(
    start_date=date(2024, 1, 15),
    end_date=date(2024, 1, 20),
)
state, events = run_digest_workflow_with_approval(request, require_approval=True)

print(state.status)  # "paused"
print(state.pending_approval)  # True

# 2. Simulate approval (in real app, this is via API)
state.pending_approval = False
state.approved_by = "reviewer"
state.approved_at = datetime.utcnow()

# 3. Resume
final_state, new_events = resume_workflow(state)

print(final_state.status)  # "completed"
print(final_state.approved_by)  # "reviewer"
```

## Running the API

```bash
cd /Users/davidwhite/Projects/llm-orchestrator
source .venv/bin/activate
uvicorn src.api.app:app --reload

# API available at http://localhost:8000
# Docs at http://localhost:8000/docs
```
