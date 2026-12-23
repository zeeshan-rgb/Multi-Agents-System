# Product requirements

**Status: approved for Phase 1. Only the Phase 1 API is built; see the [roadmap](PRODUCT_ROADMAP.md).** The original brief is kept word for word in [SOURCE_BLUEPRINT.md](SOURCE_BLUEPRINT.md).

## The product

A subscription service where a small software company gives AI agents an objective. The agents plan the work, use the company's connected systems, check their results, and ask a person before doing anything risky.

It starts with two engines that work alone or together:
- **Data Intelligence** answers business questions from the company's own data and watches its metrics.
- **Software Engineering** investigates issues in the company's code and proposes tested pull requests.

## Who it is for

Software-first companies of roughly 5 to 50 people, with a PostgreSQL or MySQL database, code on GitHub and no data team. This size range is an assumption.

| Person | Needs |
| --- | --- |
| Founder or manager | Trustworthy answers about the business without waiting for an engineer |
| Developer | Routine bugs investigated, with a tested fix ready to review |
| Administrator | Control over access, approvals and spending |

## Why someone would choose it

Each engine alone enters a crowded market:

| Area | Existing options | What it means for us |
| --- | --- | --- |
| Coding agents | GitHub Copilot turns an assigned issue into a pull request; Devin competes directly | We will not win on code generation alone |
| Data analysts | Julius, Hex, and Metabase, whose open-source edition includes AI querying | Plain-language SQL is not a differentiator |
| Agent builders | Lindy, Relevance AI, n8n, CrewAI | A workflow builder is expected, not special |

The gap to test is **the link between the two**: a metric goes wrong, the platform finds the likely code change, proposes a tested fix, and then checks whether the metric recovered. This comes from a quick search of mostly secondary sources, not from customer interviews or hands-on trials.

## First release: two journeys and the link between them

**Journey A, ask the data.** Connect a read-only PostgreSQL database, ask a question, and get an answer with the SQL, the source tables and a chart. Save it as a monitored metric.

**Journey B, fix an issue.** Connect a GitHub repository and describe a bug. Review the plan. The platform changes code in a sandbox, runs the tests, has a separate agent review the result, and opens a pull request after approval.

**Link, metric to fix.** A monitored metric becomes abnormal, which starts Journey B with the evidence attached. After the fix is merged, the platform reports whether the metric changed. It reports a correlation, not proof of cause.

### Agents in the first release

The blueprint names 17 agents. Each one adds cost, delay and another handoff that can fail, so we start with six and add more when an evaluation shows a separate agent does better.

| Agent | Covers these blueprint roles |
| --- | --- |
| Data Intelligence Manager | Manager, Data Researcher |
| SQL Analyst | Database Analyst, SQL Analyst |
| Insight Reporter | Business Intelligence, Reporting |
| Engineering Manager | Engineering Manager, Software Architect |
| Developer | Repository Analyst, Developer, Debugger |
| Reviewer | QA Engineer, Code Reviewer |

Later: Data Quality, Forecasting, Documentation and DevOps agents.

## Requirements for every answer and action

1. Analytical answers label each statement as a verified fact, statistical observation, correlation, hypothesis, recommendation or unknown.
2. Every figure links to the query and source that produced it.
3. An agent never marks its own work as successful. A test, a validator or a different agent decides.
4. Every run shows its steps, tools, cost and approvals.
5. Every run has a spending limit, and stops when it reaches it.
6. The interface never shows sample data as if it were real.

## Acceptance criteria for the first release

These are the blueprint's 24 targets, grouped by the phase that must prove each one.

| Phase | Must be demonstrated |
| --- | --- |
| 1 | Registration and login · Organization and workspace creation · Audit logging · Tenant isolation |
| 2 | Secure AI provider configuration · Successful model calls · AI usage tracking |
| 3 | Agent creation and configuration · Agent execution · Execution history |
| 4 | Structured communication · Delegation · Workflow execution · Recovery after a crash · Approval enforcement |
| 5 | PostgreSQL connection · Natural-language analytics · Safe SQL |
| 6 | GitHub connection · Repository analysis · Engineering task · Isolated testing · Reviewable pull request |
| 7 | Cross-engine events |

## How we will judge quality

Targets are set after a baseline exists. We will not publish a number we have not measured.

- **Data:** the share of benchmark questions with the correct result, and the share of wrong answers given confidently.
- **Engineering:** the share of benchmark issues where hidden tests pass and existing tests still pass.
- **Platform:** cross-tenant access attempts that succeed (must be zero), actions run without a required approval (must be zero), and cost per completed task.

## Not in the first release

Visual workflow builder, marketplace, knowledge hub, digital twin, forecasting, cost-based model selection, other departments, self-hosting, MySQL, Excel, and automatic merging or deployment. They remain on the [roadmap](PRODUCT_ROADMAP.md), except self-hosting, merging and deployment, which have no phase yet.

## Assumptions to confirm

| Assumption | If it is wrong |
| --- | --- |
| Customers will connect a read-only production replica | We need file upload or a warehouse connector first |
| Customers can bring their own AI provider key at first | Platform-managed keys and billing move earlier |
| Customers accept their code going to cloud AI providers | We need provider controls, or a different target customer |
| The link between the engines is worth paying for | We should focus on one engine |

The last one matters most and costs little to test: ask 5 to 10 founders about the last time a metric dropped and how they found the cause.
