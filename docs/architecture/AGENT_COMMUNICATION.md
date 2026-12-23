# Agents and communication

**Status: planned.** In Phase 3 the typed models in code replace the tables below as the source of truth.

## What an agent is

An agent is a versioned record: instructions, model, allowed tools, input and output formats, highest permitted risk tier, time limit, step limit and budget. Publishing a version freezes it. Every run records the exact version it used.

Agents do not talk to each other directly. They return structured output, and the platform validates it, checks permission, stores it and delivers it.

## Message envelope, version 1

| Field | Type | Rule |
| --- | --- | --- |
| `message_id` | UUID | Set by the platform |
| `schema_version` | integer | `1` |
| `type` | text | One of the types below |
| `org_id`, `workspace_id` | UUID | Set by the platform from the task, never taken from agent output |
| `task_id` | UUID | Must belong to that workspace |
| `source_agent_id` | UUID or null | Set by the platform; null means the platform or a user |
| `target_agent_id` | UUID or null | Null means the platform decides |
| `payload` | object | Validated against the format for its type |
| `requires_approval` | boolean | Set by the policy engine, not the agent |
| `correlation_id` | UUID | Shared by everything that came from one request |
| `causation_id` | UUID or null | The message or event that led to this one |
| `idempotency_key` | text | Unique per organization; a repeat returns the first result |
| `created_at` | time | UTC, set by the platform |

An agent supplies only the type, target and payload. The platform sets everything else, so an agent cannot impersonate another agent or tenant.

## Message types

| Type | Sent by | Payload |
| --- | --- | --- |
| `task.delegate` | Manager | objective, success criteria, inputs, budget |
| `task.result` | Specialist | output, evidence, confidence, unresolved questions |
| `task.failed` | Specialist or platform | reason code, explanation, whether a retry could help |
| `assistance.request` | Specialist | question, what was tried |
| `finding.share` | Any agent | statement, claim type, evidence |
| `approval.request` | Platform | action, exact arguments, evidence, risk |
| `approval.decision` | Platform | decision, reason, who decided |

**Claim types** for findings: `verified_fact`, `statistical_observation`, `correlation`, `hypothesis`, `recommendation`, `unknown`. A `verified_fact` without evidence is rejected.

## Limits on delegation

| Limit | Default |
| --- | --- |
| Depth | 3 levels below the original task, enforced by the database |
| Tasks created by one run | 20 |
| Budget | A child's budget comes out of its parent's remaining budget |
| Time | A child cannot outlast its parent's deadline |
| Permissions | A child never has more access than its parent or the user who started the run |

These defaults are starting points to adjust after measurement.

## Events between engines, version 1

Events use the same identifiers as messages, plus `event_type`, `source` and `occurred_at`. They are delivered at least once, so consumers check the idempotency key.

| Event | Published by | Used by |
| --- | --- | --- |
| `data.metric.anomaly_detected` | Data Intelligence | Software Engineering |
| `engineering.fix.proposed` | Software Engineering | Command center |
| `engineering.pull_request.merged` | Software Engineering | Data Intelligence, to watch for recovery |
| `data.metric.recovery_checked` | Data Intelligence | Command center |

Example:

```json
{
  "event_type": "data.metric.anomaly_detected",
  "schema_version": 1,
  "source": "data_intelligence",
  "payload": {
    "metric": "checkout_completion_rate",
    "window": {"from": "2026-12-01T00:00:00Z", "to": "2026-12-02T00:00:00Z"},
    "expected_range": [0.61, 0.68],
    "observed": 0.42,
    "method": "seasonal_baseline",
    "query_id": "7d0c2f7e-3f0b-4a53-9a63-0e6f0f0a1b11",
    "claim_type": "statistical_observation"
  }
}
```

An event is a reason to investigate, not permission to act. The investigation runs under its own permissions, budget and approvals.

**Changing a format:** adding an optional field keeps the version. Anything else is a new version, and the old one is supported until no stored run uses it.
