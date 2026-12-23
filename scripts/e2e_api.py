"""Starts the API for browser tests on port 8411, with a database that is recreated each time.

Run by Playwright. Only the database named abp_e2e is ever dropped.
"""

import os
import shutil
import sys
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

# Browser tests never reach a real AI provider: only the network is replaced, by the test double.
sys.path.insert(0, str(ROOT / "apps" / "api"))
from abp.main import create_app  # noqa: E402
from abp.model_gateway.providers import default_providers  # noqa: E402
from tests.fake_providers import FakeProviders  # noqa: E402

app = create_app(providers=default_providers(FakeProviders().transport))
uvicorn.run(app, port=8411, log_level="warning")
