"""Runs migrations as the schema owner, never as the application's own roles."""

from alembic import context
from sqlalchemy import create_engine, pool

from abp.core.config import get_settings

url = context.config.attributes.get("url") or get_settings().migration_database_url.get_secret_value()

if context.is_offline_mode():
    raise SystemExit("Offline mode is not supported: migrations run SQL files directly.")

engine = create_engine(url, poolclass=pool.NullPool)
with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
