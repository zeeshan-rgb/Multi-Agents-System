# Project context

Read this first in every session, and keep it up to date as the project moves on.

## What we are building
An Agentic AI Workforce Platform (SaaS) for small software companies. Two engines first, Data Intelligence and Software Engineering, plus the link between them: metric drops, agent finds the cause in code, proposes a tested fix, checks recovery.

- Original brief: `docs/product/SOURCE_BLUEPRINT.md` (read-only, do not edit)
- GitHub: https://github.com/zeeshan-rgb/Multi-Agents-System (**public**, by the owner's choice on 2026-12-23, including the blueprint and strategy)
- Document index: `README.md`

## Current status
- 2026-12-23: Owner approved Phase 0 and started Phase 1. API side done: tasks 1.2 to 1.8 and 1.10. 37 tests pass, plus lint, types and module boundaries.
- Next is 1.9, the web app. First commit `c0d1445` is on `main`, and its CI run passed (checks, tests, secret scan).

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
- FastAPI nests included routers, so never loop over `app.routes`. Use `list_endpoints` in `abp.permissions`.
- `E:\Polarion`, `E:\Polarion Customization` and `E:\Chronos*` are separate projects. Leave them alone.

## Open questions
- Product name?

## Next steps
1. Task 1.9, the web app, in `docs/product/PRODUCT_ROADMAP.md`.
