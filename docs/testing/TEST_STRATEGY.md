# Test strategy

**Status: in use for the API and the web app.** Workflow, recovery and agent evaluation tests are added with those features.

Tests use a real PostgreSQL database, because the main risk (one customer seeing another's data) is enforced there. Each run creates its own database and removes it.

| File | Proves |
| --- | --- |
| `test_schema.py` | The 29 database rules, isolation on every tenant table, separation of the two logins |
| `test_accounts.py` | Registration, sessions, recovery, rate limits, no account disclosure |
| `test_organizations.py` | Roles, ownership, invitations, audit log |
| `test_access.py` | Rules for every endpoint, including future ones |
| `test_providers.py` | What each provider's library sends and how answers, refusals and failures are read |
| `test_model_gateway.py` | Key encryption, prices, spending limits under simultaneous calls, retries, fallback, records |

No test calls a real AI provider. `tests/fake_providers.py` replaces only the network, so the providers' real libraries and our adapters still run. Its answers follow the providers' documentation, which can differ from what the services really do: **real calls are still to be made.**

`test_access.py` reads the list of endpoints from the app. A new organization endpoint is tested for isolation automatically, and the test fails if it has no example request.

On 2026-12-23 three protections were broken on purpose, one at a time: tenant context limited to one transaction, committing before replying, and locking owners. The matching test failed each time. The same was done for the spending lock and for binding a stored key to its organization.

Browser tests in `apps/web/e2e` drive real Chrome against a production build and the real API. They cover the whole journey from registration to removing a member, connecting a provider and trying a model, account recovery, returning to the right page after sign-in without being sent to another site, every organization page at phone width, and recovery from a failed request.

**Not covered yet:** browsers other than Chrome, a screen reader check by a person, load, a two-factor flow, and an outside security review.
