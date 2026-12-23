from pathlib import Path
from typing import Any

import psycopg
from sqlalchemy import make_url

from abp.core.config import Settings


def test_database_rules(settings: Settings, admin: psycopg.Connection[Any]) -> None:
    """Runs the SQL checks in a transaction that is rolled back."""
    lines = (Path(__file__).parent / "schema_checks.sql").read_text(encoding="utf-8").splitlines()
    script = "\n".join(line for line in lines if not line.startswith("\\"))
    passed: list[str] = []
    admin.add_notice_handler(lambda d: passed.append(d.message_primary or ""))
    admin.autocommit = False
    try:
        admin.execute(script.encode())
    finally:
        admin.rollback()
    assert len([m for m in passed if m.startswith("PASS")]) == script.count("SELECT expect_") == 29


def test_every_tenant_table_is_isolated(admin: psycopg.Connection[Any]) -> None:
    """Covers tables added by later migrations too."""
    rows = admin.execute(
        "SELECT c.relname, c.relrowsecurity AND c.relforcerowsecurity FROM pg_class c "
        "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'org_id' AND NOT a.attisdropped "
        "WHERE c.relkind IN ('r', 'p') AND c.relnamespace = 'public'::regnamespace"
    ).fetchall()
    assert len(rows) >= 27
    assert [name for name, isolated in rows if not isolated] == []


def test_the_two_logins_cannot_reach_each_others_data(settings: Settings) -> None:
    def denied(url: str, query: str) -> bool:
        plain = make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)
        with psycopg.connect(plain) as conn:
            row = conn.execute(
                "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user"
            ).fetchone()
            assert row == (False,)
            try:
                conn.execute(query.encode())
            except psycopg.errors.InsufficientPrivilege:
                return True
        return False

    app, auth = settings.app_database_url.get_secret_value(), settings.auth_database_url.get_secret_value()
    for query in (
        "SELECT password_hash FROM users",
        "SELECT * FROM sessions",
        "SELECT * FROM account_tokens",
    ):
        assert denied(app, query), query
    for query in ("SELECT * FROM organizations", "SELECT * FROM tasks", "SELECT * FROM secrets"):
        assert denied(auth, query), query
