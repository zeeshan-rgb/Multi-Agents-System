"""Database access. Every transaction states who it is for, so tenant context cannot be forgotten."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import Connection, create_engine, text

from abp.core.config import Settings


class Database:
    def __init__(self, settings: Settings) -> None:
        options = {"pool_size": 5, "max_overflow": 5, "pool_pre_ping": True, "hide_parameters": True}
        self._app = create_engine(settings.app_database_url.get_secret_value(), **options)
        self._auth = create_engine(settings.auth_database_url.get_secret_value(), **options)

    @contextmanager
    def tenant(self, *, user_id: UUID, org_id: UUID | None) -> Iterator[Connection]:
        """Tenant data, limited by row-level security. Callers must check membership (see permissions)."""
        with self._app.begin() as conn:
            # The last argument makes the setting local to this transaction, so a pooled
            # connection never carries one tenant's context to the next request.
            conn.execute(
                text("SELECT set_config('app.user_id', :u, true), set_config('app.org_id', :o, true)"),
                {"u": str(user_id), "o": str(org_id) if org_id else ""},
            )
            yield conn

    @contextmanager
    def accounts(self) -> Iterator[Connection]:
        """Users, sessions and sign-in records. This login cannot read tenant data."""
        with self._auth.begin() as conn:
            yield conn

    def dispose(self) -> None:
        self._app.dispose()
        self._auth.dispose()
