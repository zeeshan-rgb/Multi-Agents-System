"""Append-only record of who changed what. Written in the same transaction as the change."""

import json
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text


def record(
    conn: Connection,
    *,
    org_id: UUID,
    actor_id: UUID,
    action: str,
    target: tuple[str, UUID],
    ip: str | None = None,
    **details: Any,
) -> None:
    conn.execute(
        text(
            "INSERT INTO audit_logs (org_id, actor_kind, actor_id, action, target_kind, target_id, details, ip) "
            "VALUES (:org, 'user', :actor, :action, :kind, :target, CAST(:details AS jsonb), CAST(:ip AS inet))"
        ),
        {
            "org": org_id,
            "actor": actor_id,
            "action": action,
            "kind": target[0],
            "target": target[1],
            "details": json.dumps(details, default=str),
            "ip": ip,
        },
    )
