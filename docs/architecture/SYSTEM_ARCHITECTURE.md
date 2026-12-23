# System architecture

**Status: the API foundation (`core`, `identity`, `permissions`, `audit`) and the web app for it are built. Everything else is planned.** The reasons behind the main choices are in the [decision log](../decisions/ARCHITECTURAL_DECISIONS.md).

```mermaid
flowchart LR
  Web[Web app<br/>Next.js] --> API[API process<br/>FastAPI]
  API --> PG[(PostgreSQL)]
  API --> T[Temporal]
  T --> W[Worker process<br/>agents and engines]
  W --> PG
  W --> PE{Policy engine}
  PE --> TG[Tool gateway]
  W --> MG[Model gateway]
  MG --> AI[Claude, OpenAI, Gemini]
  TG --> Ext[GitHub, customer databases]
  TG --> SB[Sandbox<br/>no keys, no network]
```

The API and the worker are one codebase running as two processes. The sandbox is separate because it runs code we do not trust.

## Modules

```
apps/
  api/src/abp/
    core/            settings, database sessions, mail, rate limits
    identity/        accounts, sessions, organizations, workspaces, roles
    permissions/     permission checks and the policy engine
    approvals/       requests, decisions, single use
    audit/           append-only log
    model_gateway/   provider adapters, prices, budgets
    agents/          registry, versions, agent loop
    tool_gateway/    the only way to reach an external system
    workflows/       Temporal workflows and activities
    events/          outbox and delivery
    integrations/    connections, credentials, health
    billing/         entitlements and metering
    engines/data_intelligence/
    engines/software_engineering/
  web/               Next.js app
tests/               unit, integration, contract, security, evaluation, end_to_end
```

Knowledge, evaluations, notifications and the marketplace become modules in the phase that builds them.

**Dependency rules, checked in CI**
1. Engines may use platform modules. Platform modules never import an engine.
2. The two engines never import each other. They communicate only through events.
3. Only `tool_gateway` opens connections to customer systems, and only `model_gateway` calls AI providers.
4. Only `integrations` decrypts credentials. It hands them to a gateway in memory and never to an agent, a log or a workflow payload.

A new department is therefore one more folder under `engines/` that registers its agents, tools and events.

## What happens when a user submits an objective

1. The API checks permission and budget, then saves the task and its outbox event in one transaction.
2. The worker starts a Temporal workflow. Temporal keeps the progress, so a crash resumes instead of restarting.
3. The manager agent proposes a plan as structured data. The platform rejects it if it uses unknown agents or tools, or goes over budget.
4. Specialist agents run. Each tool call passes through the policy engine, which allows it, denies it or asks for approval.
5. An independent check decides whether the result meets the success criteria.
6. The result, evidence, cost and history are saved, and the user sees progress throughout.

## Model gateway

One interface with an adapter for each provider. Agents name a model from the registry and never call a provider directly.

- **Before a call:** estimate the highest possible cost and reserve it against the run, workspace and organization limits. If it does not fit, the call is not made.
- **After a call:** replace the reservation with the actual cost and record tokens, time and outcome.
- **Retries:** only for rate limits, timeouts and server errors, with increasing delays and a fixed maximum.
- **Fallback:** only to a model the workspace has approved, and always recorded. A refusal is not a reason to try another provider.

- **Setup:** nothing is sent until the organization has a monthly limit and the workspace has a key and an approved model.
- **Lost answers:** if we cannot learn what a call cost (a timeout, or our own crash), the whole reservation counts as spent and is marked as an estimate.
- **Provider libraries:** the adapters set the address, the key and the allowed headers themselves, and turn the libraries' own retries off. Environment variables could otherwise redirect a key, and hidden retries would escape the budget.

Prices were read from the official price pages on 2026-12-23; the links are in `migrations/sql/0003_model_gateway.sql`. A price change is a new row with a later start date. **Limits of the cost figures:** they assume standard, global prices. Regional processing surcharges and negotiated discounts are not included, so the provider's invoice is the final word.

Text only for now. Tool use, streaming and answers above 16,000 tokens come with the agents in Phase 3.

## Data Intelligence: how SQL is made safe

Each layer assumes the one before it can fail.

1. The customer supplies a read-only database account. We test that it cannot write, and refuse to connect if it can.
2. The SQL is parsed. Only one `SELECT` is allowed, only on permitted tables, and with no functions outside an allowed list.
3. It runs in a read-only transaction with a time limit and a row limit.
4. Columns marked sensitive are masked before a result reaches an AI model.
5. The query, sources, row count and time are saved with the answer.

Results are examined locally with DuckDB or Polars, so AI models receive summaries rather than whole tables where possible.

## Software Engineering: how code is made safe

1. A GitHub App gives short-lived access to the selected repositories only.
2. Code is copied into a new sandbox with no keys, limited CPU, memory and time, and no network. Dependencies are installed in an earlier step that can reach only package registries.
3. The agent edits code in the sandbox. Tests run there, and their real output is saved.
4. A different agent reviews the change and the test results.
5. After approval, the platform (not the sandbox) pushes a branch and opens a pull request. It has no ability to merge.

## Running it

| | Local | Hosted |
| --- | --- | --- |
| Database | PostgreSQL on D: | Managed PostgreSQL |
| Workflows | Temporal development server | Temporal Cloud or self-hosted, decided in Phase 11 |
| Files | A local folder | Object storage |
| Encryption keys | A local key file outside the repository | A managed key service |
| Sandbox | Container engine in WSL, from Phase 6 | Isolated workers, decided in Phase 6 |

Logs, metrics and traces use OpenTelemetry. Every record carries the correlation ID of the original request. Prompts and customer data are kept out of logs.
