# Architectural decisions

Each entry is a reversible default unless it says otherwise. ADR-001 to ADR-009 were accepted when the owner approved Phase 1 on 2026-12-23.

## ADR-001: Work in `E:\New Project` for now
**Accepted, changed on 2026-12-23.** The blueprint suggests code on D: and data on E:. The owner asked for the project folder on E:, which also has the most free space (56 GB, against 38 GB on D:). Nothing in the design depends on the path. PostgreSQL and its data are in `D:\AI-Startup`, at the owner's request.

## ADR-002: One backend application with strict modules
**Accepted.** One FastAPI codebase runs as two processes, an API and a worker. Modules call each other only through typed interfaces, and an import check in CI enforces this.

This changes the blueprint's layout. Its top-level Python folder named `platform/` has the same name as a standard-library module, and importing the wrong one causes confusing failures. Python code goes in `apps/api/src/abp/` instead, with the same module names below it.

## ADR-003: Tenant isolation from Phase 1, not Phase 10
**Accepted.** The blueprint lists multi-tenancy in Phase 10. Adding it later would mean changing every table and query, and one missed query leaks a customer's data. The tested schema already includes it. Phase 10 keeps billing, external security testing and backups.

## ADR-004: Our own small model gateway instead of LiteLLM
**Accepted.** The blueprint allows "LiteLLM or a compatible provider gateway". LiteLLM's PyPI package was reported compromised twice in 2026: [versions 1.82.7 and 1.82.8 in March](https://bleepingcomputer.com/news/security/popular-litellm-pypi-package-compromised-in-teampcp-supply-chain-attack) and [version 1.107.0 in October](https://www.helpnetsecurity.com/2026/10/22/litellm-compromised-supply-chain-attack-pypi-docker/). Both releases stole credentials, and our gateway holds every customer's AI provider keys.

We need three providers, so we wrap their official SDKs behind one `ModelProvider` interface.
**Cost:** we maintain three adapters and the price table ourselves. **Revisit** if we need many more providers; LiteLLM could then sit behind the same interface.

## ADR-005: Temporal owns durable state, LangGraph owns reasoning
**Accepted.** If both store progress, they can disagree after a crash. Temporal is the only durable record of a run, and LangGraph's own checkpointing stays off. Waiting for a person happens in Temporal, never inside a running agent step.

Temporal has an [official LangGraph integration](https://docs.temporal.io/develop/python/integrations/langgraph), but it was [announced as a public preview](https://temporal.io/blog/temporal-langgraph-plugin-durable-execution). Phase 4 starts with a short trial of it. The fallback is to run each agent step as a normal Temporal activity.

## ADR-006: Local development without Docker until Phase 6
**Accepted.** Docker is not installed, C: has 3.5 GB free and about 1 GB of RAM was free when checked. Phases 1 to 5 can use PostgreSQL on D: and Temporal's single-file development server.

Phase 6 runs AI-written code, which needs real isolation. That requires a container engine in WSL with its disk on E:, or a remote sandbox. There is no unsandboxed fallback.

## ADR-007: Events through a database outbox
**Accepted.** An event is saved in the same transaction as the change that caused it, then delivered by the worker. This avoids lost events without adding a message broker. Consumers must tolerate receiving an event twice.

## ADR-008: The first release is one complete path per engine
**Accepted.** The blueprint's 24 acceptance criteria stay as the target for the first meaningful release. We reach them through two narrow, working journeys (see the [requirements](../product/MASTER_PRD.md)), not by building all the listed capabilities and 17 agents at once.

## ADR-009: Exact, hashed dependency versions
**Accepted.** Because of the incidents in ADR-004, every dependency is locked with hashes, and new releases wait at least seven days before we adopt them, except urgent security fixes. The worker that runs untrusted code never holds provider keys.

Versions checked on 2026-12-23: FastAPI 0.168.4, Pydantic 2.14.4, SQLAlchemy 2.1.10, Alembic 1.20.1, LangGraph 1.3.6, temporalio 1.38.0, sqlglot 30.41.0, DuckDB 2.0.1, Polars 2.2.0, Next.js 16.5.3, React 19.3.1, TypeScript 7.1.2, Tailwind 4.3.5. The installed Python 3.11.9 and Node 24 meet their stated minimums. Compatibility between them is not tested yet.

## ADR-010: One emailed link for registration and password recovery
**Accepted, 2026-12-23.** Registration asks only for an email address. The link sent there sets the password and proves ownership. Otherwise someone could register another person's address with a password they know, and wait for the owner to confirm it.

## ADR-011: SQL written directly, without an object mapper
**Accepted, 2026-12-23.** The database enforces the important rules, so queries stay visible and close to the schema. SQLAlchemy provides connections, transactions and safe parameters. **Cost:** column names are checked by tests, not by the type checker.

## ADR-012: No AI call without a spending limit, and no hidden change of model
**Accepted, 2026-12-23.** The gateway refuses every call until the organization has a monthly limit. An unlimited default would be easier to start with, but one runaway agent could cost a customer a great deal.

Anthropic can move a refused request to another model by itself. We leave that off, because it could use a model the workspace has not approved, at a price we did not reserve. Our own fallback uses only approved models and records each change.
