# Roadmap

**Phase 1 is complete. Phase 2, the model gateway, is built and tested without real AI calls. It is finished once a real call has been made with each provider.**

The blueprint contains two different phase lists. This uses the one in Part 15, with tenant isolation moved to Phase 1 ([ADR-003](../decisions/ARCHITECTURAL_DECISIONS.md)). The blueprint's 9 to 12 months assumed a small team and is not a commitment, so this lists order, not dates.

A phase is finished only when its demonstration works, its tests pass and the documents match the code.

| Phase | Delivers | Finished when |
| --- | --- | --- |
| 0 Discovery | Requirements, architecture, tested schema, security model | The owner approves it |
| 1 Foundation | Accounts, organizations, workspaces, roles, audit log, app shell | Two organizations can sign up and cannot reach each other's data |
| 2 Model gateway | Three providers, encrypted keys, cost tracking, spending limits | A real call is made and costed for each provider with a key supplied |
| 3 Agent runtime | Agent registry, versions, tool gateway, execution history | A configured agent uses a tool within its limits |
| 4 Workflows | Delegation, messages, approvals, recovery | The worker is killed mid-run and the run finishes without repeating an action |
| 5 Data Intelligence | Journey A | Benchmark questions are answered and scored |
| 6 Software Engineering | Journey B | Benchmark issues become reviewable pull requests |
| 7 Cross-engine | Metric to fix and back | The full loop runs on a demonstration project |
| 8 Builder and command center | Visual workflows, agent overview, MySQL and Excel | A user builds and runs a workflow without code |
| 9 Knowledge and evaluation | Knowledge hub, scorecards, cost-based model choice | Answers cite sources the user is allowed to see |
| 10 Commercial readiness | Billing, quotas, backups, external security test | A restore is rehearsed and no serious finding is open |
| 11 Beta | Cloud deployment, pilot companies | Pilots complete journeys without our help |
| 12 Launch and expansion | Public launch, marketplace, digital twin, further departments | Set after the beta |

Phases 0 to 7 make up the first meaningful release. **Talk to customers during Phases 1 to 4,** not only in Phase 11, because Phase 7 is the expensive bet.

## Phase 1 tasks

Each one is a small change with its own tests.

**All ten tasks are done.**

| # | Task | Done when |
| --- | --- | --- |
| 1.1 | Repository setup: Python and web projects, locked dependencies, formatting, type checks, CI | CI passes on an empty app |
| 1.2 | PostgreSQL on D: and migrations from the tested schema | The 29 schema checks pass in CI |
| 1.3 | Request context: database sessions that always set the tenant | A pooled connection never carries one tenant's context to the next |
| 1.4 | Registration, login, logout, sessions, rate limits | Tests cover expired, revoked and reused sessions |
| 1.5 | Email verification and password recovery, with a local mail stub | Links work once and expire |
| 1.6 | Organizations, workspaces, invitations | An invited user joins with the right role |
| 1.7 | Permission checks on every endpoint | A test fails if any endpoint lacks a declared permission |
| 1.8 | Audit log | Every change to members or settings is recorded |
| 1.9 | Web app: sign-in, organization setup, settings, app shell with honest empty states | The whole journey passes in a browser test |
| 1.10 | Isolation test across all endpoints | Organization B gets "not found" for every resource of organization A |

## Blocked or needing the owner

| Needed | By | Why |
| --- | --- | --- |
| AI provider API keys, entered by the owner | Now, to finish Phase 2 | Real calls cannot be tested without them |
| Container engine on E:, or a remote sandbox | Phase 6 | AI-written code must run in isolation; C: has only 3.5 GB free |
| GitHub App registration | Phase 6 | Repository access |
| More free memory | Now | Windows ran out of memory during Phase 1, with Polarion, Chrome and other projects running |
| Real visitor addresses behind the web server | Phase 11 | The API sees the web server's address for everyone, so rate limits per address are shared. The hosting setup must pass the real address safely. |
| A mail provider | Phase 11 | Emails are only written to files today |
