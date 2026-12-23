# Security and permission model

**Status: partly implemented.** Items marked "tested" have automated tests. The rest is planned. No outside review has been done.

## The main principle

**AI output is a request, never an authorization.** Agents read text that attackers can influence: issues, code, database rows, documents. We assume that sooner or later an agent will be tricked, and design so that a tricked agent still cannot do serious harm.

## Risk tiers

Every tool has a fixed minimum tier. An organization can make a tool stricter but never looser.

| Tier | What happens | Examples |
| --- | --- | --- |
| Automatic | Runs if the user and agent have permission | Read-only queries, repository reads, sandboxed tests |
| Controlled | Runs only if the workspace enabled it in advance; otherwise asks | Opening a pull request, writing to an external API, messaging a customer |
| Human approval | Always needs a person to approve that exact action | Production changes, sensitive merges, deletion, permission changes |

**Never available:** moving money. The platform may prepare information about a payment, but has no tool that makes one. This is stricter than the blueprint, which lists financial transactions under human approval in Part 13 and bars autonomous transfers in Part 5.4.

In the first release, opening a pull request always asks. Merging and deploying have no tool at all.

## The decision for each tool call

All must pass, and any error means no:
1. The person who started the run still has the permission.
2. The agent version is allowed to use this tool and this connection.
3. The tool's tier is within the agent's highest permitted tier.
4. The arguments are valid.
5. There is budget and rate limit left.
6. If approval is needed, there is an approved, unexpired, unused approval for these exact arguments.

The approver sees the real arguments and evidence, not only the agent's summary. The person who started a run may approve its actions by default, since many customers are very small. Organizations can require a second person.

## Roles

| | Owner | Admin | Manager | Developer | Analyst | Viewer |
| --- | :-: | :-: | :-: | :-: | :-: | :-: |
| View results | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Ask data questions | ✓ | ✓ | ✓ | ✓ | ✓ | |
| Run engineering tasks | ✓ | ✓ | ✓ | ✓ | | |
| Edit agents and workflows | ✓ | ✓ | ✓ | ✓ | | |
| Approve actions | ✓ | ✓ | ✓ | | | |
| Manage connections and keys | ✓ | ✓ | | | | |
| Manage members, policies and limits | ✓ | ✓ | | | | |
| Billing | ✓ | ✓ | | | | |
| Delete the organization, change owner | ✓ | | | | | |

Code checks named permissions such as `approvals.decide`, not role names, so custom roles can be added later.

## Threats

| Threat | Main defences | State |
| --- | --- | --- |
| One tenant reads another's data | Row-level security, tenant-aware foreign keys, tests on every endpoint | Tested |
| Hidden instructions in an issue, document or data row | Policy engine outside the model, content marked as untrusted, few tools per agent, approval for writes | Planned |
| A tricked agent leaks data | No open web access or general network tool, fixed destinations, masking, approval of the exact content | Planned |
| Approval reused or altered | Exact-action hash, single use, expiry | Tested |
| Harmful generated SQL | Read-only account, parsed SQL, limits | Planned |
| Harmful generated code or dependencies | Isolated sandbox with no keys and no network | Planned |
| Tampering with tests to make a fix pass | Existing test changes are flagged, original tests run separately | Planned |
| Stolen provider or database keys | Envelope encryption, decrypted only in the gateways, never logged or shown again; bound to their organization so rows cannot be swapped | AI provider keys tested. Backups of the key file are still manual |
| Compromised dependency | Hashed lock files, delay before adopting releases, few dependencies | In place for Python |
| Runaway cost | Cost reserved before each call, limits on depth, tasks and steps | Depth limit and cost reservation tested, including simultaneous calls |
| Connections used to reach internal systems | Block private and metadata addresses, check again after DNS lookup and redirects | Planned |
| Account takeover | Modern password hashing, rate limits, revocable sessions, two-factor for administrators before the beta | Tested, except two-factor, which is planned |
| Misuse by our own staff | Separate database roles, logged and time-limited support access | Planned |

**What remains even with these defences:** a tricked agent can still produce a wrong or misleading answer, and a person can approve something harmful. Evidence shown next to each claim, and independent checks, reduce this but do not remove it.

## Data sent to AI providers

Questions, table structure, query results and code are sent to the provider the customer selects. Customers must be told this before connecting anything, and can exclude tables, columns and repositories. OpenAI and Google are asked not to store requests. Google may use content sent with free keys to improve its products, so the key form asks for a key from a paid project. Each provider's retention and training terms must be reviewed before the beta.

## Rules for this repository

- The GitHub repository is **public**. No keys, customer data or real connection details are ever committed.
- `.env.example` contains names only. Secret scanning runs in CI from task 1.1.
- Tests use generated data.

## To decide before the beta

Data and log retention periods, hosting region, backup recovery targets, breach notification process, and which compliance standard customers ask for first.
