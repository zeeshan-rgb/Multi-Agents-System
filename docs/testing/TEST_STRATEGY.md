# Test strategy

**Status: in use for the API.** Web, workflow, recovery and agent evaluation tests are added with those features.

Tests use a real PostgreSQL database, because the main risk (one customer seeing another's data) is enforced there. Each run creates its own database and removes it.

| File | Proves |
| --- | --- |
| `test_schema.py` | The 29 database rules, isolation on every tenant table, separation of the two logins |
| `test_accounts.py` | Registration, sessions, recovery, rate limits, no account disclosure |
| `test_organizations.py` | Roles, ownership, invitations, audit log |
| `test_access.py` | Rules for every endpoint, including future ones |

`test_access.py` reads the list of endpoints from the app. A new organization endpoint is tested for isolation automatically, and the test fails if it has no example request.

On 2026-12-23 three protections were broken on purpose, one at a time: tenant context limited to one transaction, committing before replying, and locking owners. The matching test failed each time.

**Not covered yet:** load, a two-factor flow, and an outside security review.
