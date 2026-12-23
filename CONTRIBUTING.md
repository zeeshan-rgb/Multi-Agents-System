# Working on this project

Commands are for PowerShell, from the repository root.

## First time

```powershell
python -m venv .tools
.\.tools\Scripts\python -m pip install uv==0.14.0
cd apps\api; ..\..\.tools\Scripts\uv sync --locked; cd ..\..
python scripts\dev_db.py init
cd apps\api; .venv\Scripts\alembic upgrade head
```

`dev_db.py` expects the PostgreSQL 18 Windows binaries in `D:\AI-Startup\postgresql-18`. Set `ABP_PG_HOME` to use another folder. It creates the database and a private `apps/api/.env`.

pip and uv keep their caches on C: unless `PIP_CACHE_DIR` and `UV_CACHE_DIR` point somewhere else.

## Each day

```powershell
python scripts\dev_db.py start
cd apps\api; .venv\Scripts\uvicorn --factory abp.main:create_app --reload
```

Emails are written to `apps/api/var/mail` instead of being sent. Stop the database with `python scripts\dev_db.py stop`.

## Before a commit, from `apps\api`

```powershell
.venv\Scripts\ruff check .
.venv\Scripts\ruff format .
.venv\Scripts\lint-imports
.venv\Scripts\pyright
.venv\Scripts\python -m pytest
```

## Rules

- Never edit a migration that has been shared. Add a new one: a SQL file in `migrations/sql` and a small Python file in `migrations/versions`.
- Every table holding customer data has `org_id`, forced row-level security and tenant-aware foreign keys. A test checks the security part.
- Every endpoint depends on `public`, `signed_in` or `tenant_with("permission")`.
- Record every change to members or settings with `tenant.audit(...)`.
- Never commit `.env`, keys or customer data.
