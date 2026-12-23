"""Who is calling, and what they may do.

Every endpoint must depend on exactly one of `public`, `signed_in` or `Requires(...)`.
The application refuses to start if an endpoint does not.
"""

import ipaddress
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy import Connection, text

from abp import audit
from abp.core.config import Settings
from abp.core.db import Database
from abp.core.security import token_hash


def get_db(request: Request) -> Database:
    return request.app.state.db


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


Db = Annotated[Database, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_app_settings)]


def client_ip(request: Request) -> str | None:
    """The direct peer. Proxy headers are ignored because anyone can set them."""
    try:
        return str(ipaddress.ip_address(request.client.host)) if request.client else None
    except ValueError:
        return None


def cookie_name(settings: Settings) -> str:
    return "__Host-abp_session" if settings.secure_cookies else "abp_session"


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    email: str
    display_name: str
    session_id: UUID


def public() -> None:
    """Marks an endpoint that anyone may call."""


def signed_in(request: Request, db: Db, settings: AppSettings) -> CurrentUser:
    token = request.cookies.get(cookie_name(settings))
    if token:
        with db.accounts() as conn:
            row = conn.execute(
                text(
                    "SELECT u.id, u.email, u.display_name, s.id AS session_id "
                    "FROM sessions s JOIN users u ON u.id = s.user_id "
                    "WHERE s.token_hash = :h AND s.revoked_at IS NULL AND s.expires_at > now() "
                    "AND u.disabled_at IS NULL"
                ),
                {"h": token_hash(token)},
            ).one_or_none()
        if row:
            return CurrentUser(**row._mapping)
    raise HTTPException(401, "Sign in to continue.")


User = Annotated[CurrentUser, Depends(signed_in)]


@dataclass(frozen=True)
class Tenant:
    """An open transaction inside one organization, for a confirmed member."""

    conn: Connection
    org_id: UUID
    user: CurrentUser
    role: str
    permissions: frozenset[str]
    ip: str | None

    def audit(self, action: str, target: tuple[str, UUID], **details: Any) -> None:
        audit.record(
            self.conn,
            org_id=self.org_id,
            actor_id=self.user.id,
            action=action,
            target=target,
            ip=self.ip,
            **details,
        )


class Requires:
    def __init__(self, permission: str) -> None:
        self.permission = permission

    def __call__(self, org_id: UUID, request: Request, db: Db, user: User) -> Iterator[Tenant]:
        with self.confirmed(org_id, request, db, user) as tenant:
            yield tenant

    @contextmanager
    def confirmed(self, org_id: UUID, request: Request, db: Database, user: CurrentUser) -> Iterator[Tenant]:
        with db.tenant(user_id=user.id, org_id=org_id) as conn:
            row = conn.execute(
                text(
                    "SELECT m.role_code, array_agg(p.permission_code) AS permissions "
                    "FROM organization_members m JOIN organizations o ON o.id = m.org_id "
                    "JOIN role_permissions p ON p.role_code = m.role_code "
                    "WHERE m.org_id = :org AND m.user_id = :user AND o.deleted_at IS NULL GROUP BY m.role_code"
                ),
                {"org": org_id, "user": user.id},
            ).one_or_none()
            if row is None:  # same answer whether or not the organization exists
                raise HTTPException(404, "Not found.")
            if self.permission not in row.permissions:
                raise HTTPException(403, "You do not have permission to do this.")
            yield Tenant(conn, org_id, user, row.role_code, frozenset(row.permissions), client_ip(request))


@dataclass(frozen=True)
class Member:
    """A confirmed member, without an open transaction."""

    org_id: UUID
    user: CurrentUser


class RequiresMember(Requires):
    """For endpoints that wait for an outside service, which must not hold a database connection meanwhile."""

    def __call__(self, org_id: UUID, request: Request, db: Db, user: User) -> Member:  # type: ignore[override]
        with self.confirmed(org_id, request, db, user):
            return Member(org_id, user)


def member_with(permission: str) -> Any:
    return Depends(RequiresMember(permission))


def tenant_with(permission: str) -> Any:
    # scope="function" commits before the response is sent, so a failed commit is never reported as success.
    return Depends(Requires(permission), scope="function")


def _calls(dependant: Dependant) -> Iterator[Any]:
    for child in dependant.dependencies:
        yield child.call
        yield from _calls(child)


def _access_rule(dependant: Dependant) -> str | None:
    calls = list(_calls(dependant))
    for call in calls:
        if isinstance(call, Requires):
            return call.permission
    if signed_in in calls:
        return "signed_in"
    return "public" if public in calls else None


@dataclass(frozen=True)
class Endpoint:
    method: str
    path: str
    access: str


def list_endpoints(app: FastAPI) -> list[Endpoint]:
    """Every endpoint with its access rule. Raises if one has no rule, or is of a kind we cannot check."""
    docs = {app.docs_url, app.openapi_url, app.swagger_ui_oauth2_redirect_url} - {None}
    found = []
    # app.routes alone is not enough: FastAPI nests included routers instead of listing their routes.
    for route in iter_route_contexts(app.routes):
        if route.path in docs:
            continue
        rule = _access_rule(route.dependant) if isinstance(route.original_route, APIRoute) else None
        if rule is None or route.path is None:
            raise RuntimeError(f"{route.path} does not declare who may call it")
        found += [Endpoint(method, route.path, rule) for method in sorted(route.methods or ())]
    return found
