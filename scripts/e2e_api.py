"""Starts the API for browser tests on port 8411, with a database that is recreated each time.

Run by Playwright. Only the database named abp_e2e is ever dropped.
"""

import os
import shutil
from pathlib import Path

import psycopg
import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import make_url

NAME = "abp_e2e"
ROOT = Path(__file__).resolve().parents[1]
MAIL = ROOT / "apps" / "web" / ".e2e" / "mail"

from abp.core.config import get_settings  # noqa: E402

base = get_settings()
owner = make_url(base.migration_database_url.get_secret_value())
admin = owner.set(drivername="postgresql", database="postgres").render_as_string(hide_password=False)
with psycopg.connect(admin, autocommit=True) as conn:
    conn.execute(f"DROP DATABASE IF EXISTS {NAME} WITH (FORCE)")
    conn.execute(f"CREATE DATABASE {NAME}")
shutil.rmtree(MAIL, ignore_errors=True)

for field in ("migration_database_url", "app_database_url", "auth_database_url"):
    url = make_url(getattr(base, field).get_secret_value()).set(database=NAME)
    os.environ[f"ABP_{field.upper()}"] = url.render_as_string(hide_password=False)
os.environ["ABP_WEB_ORIGIN"] = "http://localhost:3411"
os.environ["ABP_MAIL_DIR"] = str(MAIL)
get_settings.cache_clear()

command.upgrade(Config(str(ROOT / "apps" / "api" / "alembic.ini")), "head")
uvicorn.run("abp.main:create_app", factory=True, port=8411, log_level="warning")
