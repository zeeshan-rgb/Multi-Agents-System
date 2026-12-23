"""One credential per service and workspace."""

from typing import Literal
from uuid import UUID

from sqlalchemy import Connection, text

from abp.integrations.vault import Vault

Health = Literal["untested", "healthy", "failing", "revoked"]

_LIVE = "org_id = :org AND workspace_id = :ws AND integration_code = :code AND deleted_at IS NULL"


def save_key(conn: Connection, vault: Vault, org_id: UUID, workspace_id: UUID, code: str, value: str) -> bool:
    """Stores a key, replacing any earlier one. Returns whether there was an earlier one."""
    replaced = remove_key(conn, org_id, workspace_id, code)
    conn.execute(
        text(
            "INSERT INTO integration_connections (org_id, workspace_id, integration_code, name, secret_id) "
            "SELECT :org, :ws, code, name, :secret FROM integrations WHERE code = :code"
        ),
        {"org": org_id, "ws": workspace_id, "code": code, "secret": vault.store(conn, org_id, value)},
    )
    return replaced


def remove_key(conn: Connection, org_id: UUID, workspace_id: UUID, code: str) -> bool:
    """Forgets the key itself. The connection stays as a record that one existed."""
    params = {"org": org_id, "ws": workspace_id, "code": code}
    secret = conn.execute(
        text(f"SELECT secret_id FROM integration_connections WHERE {_LIVE} FOR UPDATE"),  # noqa: S608
        params,
    ).scalar_one_or_none()
    if secret is None:
        return False
    conn.execute(
        text(
            "UPDATE integration_connections SET deleted_at = now(), updated_at = now(), "  # noqa: S608
            f"health = 'revoked', secret_id = NULL WHERE {_LIVE}"
        ),
        params,
    )
    conn.execute(text("DELETE FROM secrets WHERE org_id = :org AND id = :s"), {"org": org_id, "s": secret})
    return True


def remove_all_keys(conn: Connection, org_id: UUID, workspace_id: UUID) -> None:
    codes = conn.execute(
        text(
            "SELECT integration_code FROM integration_connections "
            "WHERE org_id = :org AND workspace_id = :ws AND deleted_at IS NULL"
        ),
        {"org": org_id, "ws": workspace_id},
    ).scalars()
    for code in codes.all():
        remove_key(conn, org_id, workspace_id, code)


def read_key(
    conn: Connection, vault: Vault, org_id: UUID, workspace_id: UUID, code: str
) -> tuple[UUID, str] | None:
    """The connection's id and the key in plain text. Only the gateways may call this."""
    row = conn.execute(
        text(f"SELECT id, secret_id FROM integration_connections WHERE {_LIVE}"),  # noqa: S608
        {"org": org_id, "ws": workspace_id, "code": code},
    ).one_or_none()
    return (row.id, vault.reveal(conn, org_id, row.secret_id)) if row else None


def set_health(conn: Connection, org_id: UUID, connection_id: UUID, health: Health) -> None:
    """Does nothing if the key was replaced meanwhile, because that is a different connection."""
    conn.execute(
        text(
            "UPDATE integration_connections SET health = :h, last_checked_at = now(), updated_at = now() "
            "WHERE org_id = :org AND id = :id AND deleted_at IS NULL"
        ),
        {"h": health, "org": org_id, "id": connection_id},
    )
