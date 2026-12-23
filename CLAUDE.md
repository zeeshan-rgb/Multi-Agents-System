# Project context

Read this first in every session, and keep it up to date as the project moves on.

## What we are building
An Agentic AI Workforce Platform (SaaS) for small software companies. Two engines first, Data Intelligence and Software Engineering, plus the link between them: metric drops, agent finds the cause in code, proposes a tested fix, checks recovery.

- Original brief: `docs/product/SOURCE_BLUEPRINT.md` (read-only, do not edit)
- GitHub: https://github.com/zeeshan-rgb/Multi-Agents-System (**public**, by the owner's choice on 2026-12-23, including the blueprint and strategy)
- Document index: `README.md`

## Current status
- 2026-12-23: Owner approved Phase 0 and started Phase 1. API side done: tasks 1.2 to 1.8 and 1.10. 37 tests pass, plus lint, types and module boundaries.
- 2026-12-23: Web app (1.9) done, so Phase 1 is complete. 38 API tests and 4 browser tests pass. Merged into `main`; CI runs on every pushed branch.
- 2026-12-23: Phase 2 (model gateway) built on `feat/model-gateway`: 79 API tests and 5 browser tests pass, all with stand-in providers. **Open:** one real call per provider, which needs keys the owner enters in the app.

## Decisions
See `docs/decisions/ARCHITECTURAL_DECISIONS.md`. Accepted. The biggest changes from the blueprint: tenant isolation in Phase 1, our own model gateway instead of LiteLLM, six agents instead of 17 at first.

## Working rules
- Follow Part 21 of the blueprint: small tested steps, no fake results, no claim of completion without evidence.
- Commit with the GitHub noreply address already set in this repository, not a personal email.
- Never commit secrets or personal data. The repository is public.
- Do not pay for services, push, or install large software without the owner's approval.
- Install nothing large on C: (about 2.5 GB free on 2026-12-23). Keep caches in `.cache/`: set `PIP_CACHE_DIR`, `UV_CACHE_DIR` and `PYRIGHT_PYTHON_CACHE_DIR`.
- This machine runs out of memory. Run heavy steps one at a time, and check that each one really worked.
- PostgreSQL 18.7 is in `D:\AI-Startup` (port 55432). Start it with `python scripts/dev_db.py start`. Setup and daily commands: `CONTRIBUTING.md`.
- The master key for stored credentials is `D:\AI-Startup\abp-encryption-keys.txt`. Never print, copy into the repository, or delete it.
- Real AI calls cost the owner money. Ask before making one. Prices are dated rows in `models`; a change is a new migration.
- Google starts charging for cache writes on 2027-01-12. We ask it not to write any (`cache_control` off).
- Ports: web 3410, API 8410; browser tests 3411 and 8411. Other projects use 3000, 8000 and 8010, so check who owns a port before sending anything to it.
- The web app reads `ABP_API_URL` at run time in `src/proxy.ts`. Do not move it to `next.config.ts`, which fixes it at build time.
- In the web app, amber only ever means "a person needs to act".
- FastAPI nests included routers, so never loop over `app.routes`. Use `list_endpoints` in `abp.permissions`.
- `E:\Polarion`, `E:\Polarion Customization` and `E:\Chronos*` are separate projects. Leave them alone.

## Open questions
- Product name?

## Next steps
1. Finish Phase 2: the owner adds a key per provider on the AI page, then one small real call each. Compare the cost with the provider's own usage page.
2. Phase 3, the agent runtime.
