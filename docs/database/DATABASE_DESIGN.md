# Database design

**Status: identity, organization and audit tables are in use. The agent, workflow, approval and usage tables exist and are tested as SQL, but no feature uses them yet.**

- Core tables (40): [0001_core.sql](../../apps/api/migrations/sql/0001_core.sql). Accounts, roles and permissions (3 more tables): [0002_accounts.sql](../../apps/api/migrations/sql/0002_accounts.sql).
- Checks: [schema_checks.sql](../../apps/api/tests/schema_checks.sql). All 29 pass on PostgreSQL 18.7.
- The migrations are the source of truth. The app uses two logins: `app_user` for organization data, and `auth_user` for accounts and sessions. Neither can read the other's private tables.

## Rules the database enforces itself

| Rule | How |
| --- | --- |
| A tenant sees only its own rows | Forced row-level security on every table with `org_id`. With no context set, no rows are visible. |
| Rows cannot point at another tenant | Foreign keys include `org_id`, for example `(org_id, workspace_id)`. |
| Tasks and workflow runs follow the allowed states | Transition tables and a trigger |
| Agents cannot delegate forever | Depth is computed from the parent task and capped at 3. |
| An approval covers one exact action, once | The tool run must match the approved action's hash, and each approval can be used once. |
| Running work is not changed by edits | Published agent and workflow versions are frozen. |
| The audit log is append-only | No update or delete rights, plus a trigger that also stops the table owner |
| Retries do not duplicate work | Idempotency keys are unique per organization. |

A database superuser, or an owner who disables triggers, can still get around these rules. Production access must be limited to match (see the [threat model](../security/SECURITY_THREAT_MODEL.md)).

The application sets `app.org_id` and `app.user_id` with `SET LOCAL` in each transaction, after checking membership. `SET LOCAL` matters: a plain `SET` could leak one tenant's context to the next user of a pooled connection.

## Core relationships

Generated from migration 0001. Links to organizations, workspaces, users and roles are left out because almost every table has them.

```mermaid
erDiagram
    agent_executions ||--o{ model_usage : ""
    agent_executions ||--o{ tool_executions : ""
    agent_versions ||--o{ agent_executions : ""
    agent_versions ||--o{ agent_version_tools : ""
    agent_versions ||--o{ workflow_nodes : ""
    agents ||--o{ agent_versions : ""
    agents ||--o{ approvals : ""
    agents ||--o{ task_messages : ""
    approvals ||--o{ tool_executions : ""
    events ||--o{ event_deliveries : ""
    integration_connections ||--o{ agent_version_tools : ""
    integration_connections ||--o{ tool_executions : ""
    integrations ||--o{ integration_connections : ""
    integrations ||--o{ tool_definitions : ""
    models ||--o{ agent_versions : ""
    models ||--o{ model_usage : ""
    permissions ||--o{ role_permissions : ""
    permissions ||--o{ tool_definitions : ""
    plans ||--o{ entitlements : ""
    plans ||--o{ subscriptions : ""
    secrets ||--o{ integration_connections : ""
    tasks ||--o{ agent_executions : ""
    tasks ||--o{ approvals : ""
    tasks ||--o{ model_usage : ""
    tasks ||--o{ task_messages : ""
    tasks ||--o{ tasks : ""
    tasks ||--o{ tool_executions : ""
    tasks ||--o{ workflow_execution_steps : ""
    tool_definitions ||--o{ agent_version_tools : ""
    tool_definitions ||--o{ tool_executions : ""
    tool_definitions ||--o{ workflow_nodes : ""
    workflow_executions ||--o{ tasks : ""
    workflow_executions ||--o{ workflow_execution_steps : ""
    workflow_nodes ||--o{ workflow_edges : ""
    workflow_nodes ||--o{ workflow_execution_steps : ""
    workflow_versions ||--o{ workflow_executions : ""
    workflow_versions ||--o{ workflow_nodes : ""
    workflows ||--o{ workflow_versions : ""
```

## Tables designed later

Each group is designed in the phase that builds it, using the same `org_id` rules. The names come from the blueprint.

| Phase | Tables |
| --- | --- |
| 5 Data Intelligence | data_connections, data_assets, data_schemas, data_metrics, data_queries, data_insights, reports, dashboards |
| 6 Software Engineering | engineering_projects, repositories, repository_indexes, engineering_tasks, code_artifacts, pull_requests, test_executions |
| 9 Knowledge and evaluation | agent_memories, skills, agent_skills, knowledge documents and chunks (pgvector), evaluation datasets and results |
| 10 Commercial | invoices, notifications |
| 12 Marketplace | package listings, versions and reviews |

The blueprint's `task_assignments` is covered by `agent_executions`, which holds one row per attempt by an agent at a task.

## Choices to know about

- **IDs** are random UUIDs, which work on every supported PostgreSQL version.
- **JSONB** is used only for payloads whose shape varies by tool or message type.
- **Prices** are kept per model with an effective date, so past costs stay correct when a provider changes its prices. Plans have no price, because pricing is not validated.
- **Reservations** (`model_reservations`) hold the highest possible cost of each AI call in progress. They are replaced by a permanent `model_usage` row when the call ends.
- **Secrets** are deleted for real when a key is replaced or removed, or its workspace is deleted. The connection row stays as history, without the key.
- **Audit logs** have no foreign key to organizations, so they survive account deletion. How long to keep them is still to be decided.
