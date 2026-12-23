# Workflows

**Status: planned.** The state rules below are already implemented and tested in the [database schema](../../apps/api/migrations/sql/0001_core.sql).

## Task states

```mermaid
stateDiagram-v2
  [*] --> created
  created --> queued
  queued --> running
  running --> waiting_approval
  waiting_approval --> running: approved
  waiting_approval --> failed: rejected, no alternative
  running --> completed
  running --> failed
  completed --> [*]
  failed --> [*]
```

Any unfinished task can also become `cancelled` or `expired`. Finished states never change; trying again creates a new task linked by its correlation ID.

The blueprint asks for pause and resume, but its lifecycle has no paused state. **Workflow runs** therefore add `paused`, which can be entered from `running` and left to `running`, `cancelled` or `expired`. A pause takes effect after the current step finishes.

Automatic retries of a step do not change the task's state. Each attempt is recorded separately.

## Who is responsible for what

| Concern | Owner |
| --- | --- |
| Order of steps, waiting, timers, retries, recovery | Temporal |
| Reasoning inside one agent step | LangGraph |
| What users see, permissions, cost, history | PostgreSQL |

If Temporal and PostgreSQL disagree, Temporal decides what runs next, and a regular check corrects the PostgreSQL record and logs the difference.

Temporal payloads hold record IDs, not customer data or credentials.

## Step types

| Type | Behaviour |
| --- | --- |
| Agent | Runs a published agent version with a structured input and output |
| Tool | Calls one tool through the tool gateway |
| Condition | Compares saved values using a small, safe expression language, never code |
| Approval | Waits for a person, up to a deadline |
| Parallel and join | Runs branches together, then waits for all of them or the first success |

## Checks before publishing

A workflow version can be published only if:
- it has one start, every step can be reached, and there are no loops;
- every agent and tool exists, is enabled and is allowed in the workspace;
- each step's input matches what earlier steps produce;
- every branch of a condition leads somewhere;
- high-risk tools have an approver;
- it has a budget and a deadline.

Publishing freezes the version. Runs already in progress stay on the version they started with.

## Failure and recovery

| Failure | Response |
| --- | --- |
| Provider rate limit or timeout | Retry with increasing delays, then an approved fallback model |
| Agent output in the wrong format | One repair attempt, then the step fails |
| Worker crash | Temporal continues from the last completed step |
| Crash during an external write | Check with the external system whether it happened before trying again |
| Approval deadline passes | The task expires. No answer never counts as approval. |
| Budget reached | Stop, keep partial results and tell the user |
| Cancelled by the user | Stop after the current call, start nothing new and list what was already done |

Steps can run more than once after a crash. Every external write therefore needs an idempotency key or a check for whether it already happened. A tool with neither is never retried automatically.
