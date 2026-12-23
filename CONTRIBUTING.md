# Working on this project

Commands are for PowerShell, from the repository root.

## First time

```powershell
python -m venv .tools
.\.tools\Scripts\python -m pip install uv==0.14.0
cd apps\api; ..\..\.tools\Scripts\uv sync --locked; cd ..\..
python scripts\dev_db.py init
python scripts\make_key_file.py
cd apps\api; .venv\Scripts\alembic upgrade head; cd ..\..
cd apps\web; npm ci
```

`dev_db.py` expects the PostgreSQL 18 Windows binaries in `D:\AI-Startup\postgresql-18`. Set `ABP_PG_HOME` to use another folder. It creates the database and a private `apps/api/.env`.

`make_key_file.py` creates the key that encrypts customers' credentials, in `D:\AI-Startup\abp-encryption-keys.txt`. **Keep a safe copy.** Without that file, stored AI keys cannot be read and must be entered again. Never put it in the repository or next to a database backup.

pip and uv keep their caches on C: unless `PIP_CACHE_DIR` and `UV_CACHE_DIR` point somewhere else.

## Each day

```powershell
python scripts\dev_db.py start
cd apps\api; .venv\Scripts\uvicorn --factory abp.main:create_app --port 8410 --reload
```

In a second terminal, start the web app and open http://localhost:3410:

```powershell
cd apps\web; npm run dev
```

Set `ABP_API_URL` if the API runs somewhere else.

Emails are written to `apps/api/var/mail` instead of being sent. Stop the database with `python scripts\dev_db.py stop`.

## Before a commit, from `apps\api`

```powershell
.venv\Scripts\ruff check .
.venv\Scripts\ruff format .
.venv\Scripts\lint-imports
.venv\Scripts\pyright
.venv\Scripts\python -m pytest
```

From `apps\web`:

```powershell
npx biome check --write .
npm run build
npm run e2e
```

The browser tests use the installed Chrome and test the last build, so build first. They run on ports 3411 and 8411 with their own database, `abp_e2e`.

## Rules

- Never edit a migration that has been shared. Add a new one: a SQL file in `migrations/sql` and a small Python file in `migrations/versions`.
- Every table holding customer data has `org_id`, forced row-level security and tenant-aware foreign keys. A test checks the security part.
- Every endpoint depends on `public`, `signed_in` or `tenant_with("permission")`. Use `member_with("permission")` if it waits for an outside service, so no database connection is held meanwhile.
- Only `abp.model_gateway` may import a provider's library. Tests never call a real provider.
- Record every change to members or settings with `tenant.audit(...)`.
- Never commit `.env`, keys or customer data.
