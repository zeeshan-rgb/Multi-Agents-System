import re
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from pydantic import BaseModel, EmailStr, StringConstraints
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from abp import audit
from abp.core.mail import Mailer
from abp.core.ratelimit import limit
from abp.core.security import new_token, token_hash
from abp.identity.accounts import Name
from abp.integrations.connections import remove_all_keys
from abp.permissions import AppSettings, Db, Tenant, User, client_ip, tenant_with

router = APIRouter(tags=["organizations"])

Role = Literal["owner", "admin", "manager", "developer", "analyst", "viewer"]
CanView = Annotated[Tenant, tenant_with("org.view")]
CanManageOrg = Annotated[Tenant, tenant_with("org.manage")]
CanManageWorkspaces = Annotated[Tenant, tenant_with("workspaces.manage")]
CanViewMembers = Annotated[Tenant, tenant_with("members.view")]
CanManageMembers = Annotated[Tenant, tenant_with("members.manage")]
CanViewAudit = Annotated[Tenant, tenant_with("audit.view")]


class NameIn(BaseModel):
    name: Name


class OrganizationOut(BaseModel):
    id: UUID
    name: str
    slug: str
    role: str


class OrganizationDetailOut(OrganizationOut):
    permissions: list[str]  # lets the web app hide what the caller cannot do; the API still enforces it


class WorkspaceOut(BaseModel):
    id: UUID
    name: str
    created_at: datetime


class MemberOut(BaseModel):
    id: UUID
    user_id: UUID
    email: str
    display_name: str
    role: str


class RoleIn(BaseModel):
    role: Role


class InvitationIn(BaseModel):
    email: EmailStr
    role: Role


class InvitationOut(BaseModel):
    id: UUID
    email: str
    role: str
    expires_at: datetime


class AcceptIn(BaseModel):
    token: Annotated[str, StringConstraints(max_length=200)]


class AuditOut(BaseModel):
    id: int
    actor_id: UUID | None
    action: str
    target_kind: str
    target_id: UUID | None
    details: dict[str, Any]
    created_at: datetime


# ---------------------------------------------------------------- organizations


@router.get("/organizations")
def list_organizations(user: User, db: Db) -> list[OrganizationOut]:
    with db.tenant(user_id=user.id, org_id=None) as conn:
        rows = conn.execute(
            text(
                "SELECT o.id, o.name, o.slug, m.role_code AS role FROM organizations o "
                "JOIN organization_members m ON m.org_id = o.id "
                "WHERE m.user_id = :u AND o.deleted_at IS NULL ORDER BY o.name, o.id"
            ),
            {"u": user.id},
        ).all()
    return [OrganizationOut(**r._mapping) for r in rows]


@router.post("/organizations", status_code=201)
def create_organization(body: NameIn, request: Request, user: User, db: Db) -> OrganizationOut:
    limit(db, "create-org", str(user.id), times=10, minutes=60)
    org_id, workspace_id = uuid4(), uuid4()
    stem = re.sub(r"[^a-z0-9]+", "-", body.name.lower()).strip("-")[:40] or "org"
    slug = f"{stem}-{org_id.hex[:8]}"
    with db.tenant(user_id=user.id, org_id=org_id) as conn:
        params = {"id": org_id, "name": body.name, "slug": slug, "user": user.id, "ws": workspace_id}
        conn.execute(text("INSERT INTO organizations (id, name, slug) VALUES (:id, :name, :slug)"), params)
        conn.execute(
            text(
                "INSERT INTO organization_members (org_id, user_id, role_code) VALUES (:id, :user, 'owner')"
            ),
            params,
        )
        conn.execute(text("INSERT INTO workspaces (id, org_id, name) VALUES (:ws, :id, 'Main')"), params)
        audit.record(
            conn,
            org_id=org_id,
            actor_id=user.id,
            action="organization.created",
            target=("organization", org_id),
            ip=client_ip(request),
            name=body.name,
        )
    return OrganizationOut(id=org_id, name=body.name, slug=slug, role="owner")


@router.get("/organizations/{org_id}")
def get_organization(tenant: CanView) -> OrganizationDetailOut:
    row = tenant.conn.execute(
        text("SELECT id, name, slug FROM organizations WHERE id = :o"), {"o": tenant.org_id}
    ).one()
    return OrganizationDetailOut(**row._mapping, role=tenant.role, permissions=sorted(tenant.permissions))


@router.patch("/organizations/{org_id}")
def rename_organization(body: NameIn, tenant: CanManageOrg) -> OrganizationOut:
    row = tenant.conn.execute(
        text("UPDATE organizations SET name = :n, updated_at = now() WHERE id = :o RETURNING id, name, slug"),
        {"n": body.name, "o": tenant.org_id},
    ).one()
    tenant.audit("organization.renamed", ("organization", tenant.org_id), name=body.name)
    return OrganizationOut(**row._mapping, role=tenant.role)


# ---------------------------------------------------------------- workspaces


@router.get("/organizations/{org_id}/workspaces")
def list_workspaces(tenant: CanView) -> list[WorkspaceOut]:
    rows = tenant.conn.execute(
        text(
            "SELECT id, name, created_at FROM workspaces WHERE org_id = :o AND deleted_at IS NULL ORDER BY name"
        ),
        {"o": tenant.org_id},
    ).all()
    return [WorkspaceOut(**r._mapping) for r in rows]


def _save_workspace(tenant: Tenant, sql: str, params: dict[str, Any]) -> WorkspaceOut:
    try:
        row = tenant.conn.execute(text(sql), {**params, "o": tenant.org_id}).one_or_none()
    except IntegrityError as e:
        raise HTTPException(409, "A workspace with this name already exists.") from e
    if row is None:
        raise HTTPException(404, "Not found.")
    return WorkspaceOut(**row._mapping)


@router.post("/organizations/{org_id}/workspaces", status_code=201)
def create_workspace(body: NameIn, tenant: CanManageWorkspaces) -> WorkspaceOut:
    out = _save_workspace(
        tenant,
        "INSERT INTO workspaces (org_id, name) VALUES (:o, :n) RETURNING id, name, created_at",
        {"n": body.name},
    )
    tenant.audit("workspace.created", ("workspace", out.id), name=out.name)
    return out


@router.patch("/organizations/{org_id}/workspaces/{workspace_id}")
def rename_workspace(workspace_id: UUID, body: NameIn, tenant: CanManageWorkspaces) -> WorkspaceOut:
    out = _save_workspace(
        tenant,
        "UPDATE workspaces SET name = :n, updated_at = now() "
        "WHERE org_id = :o AND id = :w AND deleted_at IS NULL RETURNING id, name, created_at",
        {"n": body.name, "w": workspace_id},
    )
    tenant.audit("workspace.renamed", ("workspace", out.id), name=out.name)
    return out


@router.delete("/organizations/{org_id}/workspaces/{workspace_id}", status_code=204)
def delete_workspace(workspace_id: UUID, tenant: CanManageWorkspaces) -> None:
    live = (
        tenant.conn.execute(
            text("SELECT id FROM workspaces WHERE org_id = :o AND deleted_at IS NULL ORDER BY id FOR UPDATE"),
            {"o": tenant.org_id},
        )
        .scalars()
        .all()
    )
    if workspace_id not in live:
        raise HTTPException(404, "Not found.")
    if len(live) == 1:
        raise HTTPException(409, "An organization needs at least one workspace.")
    tenant.conn.execute(text("UPDATE workspaces SET deleted_at = now() WHERE id = :w"), {"w": workspace_id})
    remove_all_keys(tenant.conn, tenant.org_id, workspace_id)
    tenant.audit("workspace.deleted", ("workspace", workspace_id))


# ---------------------------------------------------------------- members


@router.get("/organizations/{org_id}/members")
def list_members(tenant: CanViewMembers) -> list[MemberOut]:
    rows = tenant.conn.execute(
        text(
            "SELECT m.id, m.user_id, u.email, u.display_name, m.role_code AS role FROM organization_members m "
            "JOIN users u ON u.id = m.user_id WHERE m.org_id = :o ORDER BY u.display_name, m.id"
        ),
        {"o": tenant.org_id},
    ).all()
    return [MemberOut(**r._mapping) for r in rows]


def _lock_member(tenant: Tenant, member_id: UUID, new_role: str | None) -> Any:
    """Load a member for a change, applying the owner rules. new_role=None means removal."""
    # Locking every owner first stops two owners from removing each other at the same moment.
    owners = (
        tenant.conn.execute(
            text(
                "SELECT id FROM organization_members WHERE org_id = :o AND role_code = 'owner' ORDER BY id FOR UPDATE"
            ),
            {"o": tenant.org_id},
        )
        .scalars()
        .all()
    )
    member = tenant.conn.execute(
        text(
            "SELECT id, user_id, role_code FROM organization_members WHERE org_id = :o AND id = :m FOR UPDATE"
        ),
        {"o": tenant.org_id, "m": member_id},
    ).one_or_none()
    if member is None:
        raise HTTPException(404, "Not found.")
    if "owner" in (member.role_code, new_role) and "org.own" not in tenant.permissions:
        raise HTTPException(403, "Only an owner can do this.")
    if member.role_code == "owner" and new_role != "owner" and len(owners) == 1:
        raise HTTPException(409, "An organization needs at least one owner.")
    return member


@router.patch("/organizations/{org_id}/members/{member_id}", status_code=204)
def change_role(member_id: UUID, body: RoleIn, tenant: CanManageMembers) -> None:
    member = _lock_member(tenant, member_id, body.role)
    tenant.conn.execute(
        text("UPDATE organization_members SET role_code = :r, updated_at = now() WHERE id = :m"),
        {"r": body.role, "m": member_id},
    )
    tenant.audit(
        "member.role_changed",
        ("member", member_id),
        user_id=member.user_id,
        old=member.role_code,
        new=body.role,
    )


def _remove(tenant: Tenant, member_id: UUID, action: str) -> None:
    member = _lock_member(tenant, member_id, None)
    tenant.conn.execute(text("DELETE FROM organization_members WHERE id = :m"), {"m": member_id})
    tenant.audit(action, ("member", member_id), user_id=member.user_id, role=member.role_code)


@router.delete("/organizations/{org_id}/members/{member_id}", status_code=204)
def remove_member(member_id: UUID, tenant: CanManageMembers) -> None:
    _remove(tenant, member_id, "member.removed")


@router.post("/organizations/{org_id}/leave", status_code=204)
def leave(tenant: CanView) -> None:
    member_id = tenant.conn.execute(
        text("SELECT id FROM organization_members WHERE org_id = :o AND user_id = :u"),
        {"o": tenant.org_id, "u": tenant.user.id},
    ).scalar_one()
    _remove(tenant, member_id, "member.left")


# ---------------------------------------------------------------- invitations


@router.get("/organizations/{org_id}/invitations")
def list_invitations(tenant: CanManageMembers) -> list[InvitationOut]:
    rows = tenant.conn.execute(
        text(
            "SELECT id, email, role_code AS role, expires_at FROM invitations WHERE org_id = :o "
            "AND accepted_at IS NULL AND revoked_at IS NULL AND expires_at > now() ORDER BY created_at DESC"
        ),
        {"o": tenant.org_id},
    ).all()
    return [InvitationOut(**r._mapping) for r in rows]


@router.post("/organizations/{org_id}/invitations", status_code=201)
def invite(
    body: InvitationIn,
    tenant: CanManageMembers,
    request: Request,
    db: Db,
    settings: AppSettings,
    tasks: BackgroundTasks,
) -> InvitationOut:
    if body.role == "owner" and "org.own" not in tenant.permissions:
        raise HTTPException(403, "Only an owner can do this.")
    limit(db, "invite", str(tenant.org_id), times=50, minutes=60)
    params = {"o": tenant.org_id, "e": body.email}
    if tenant.conn.execute(
        text(
            "SELECT 1 FROM organization_members m JOIN users u ON u.id = m.user_id "
            "WHERE m.org_id = :o AND u.email = :e"
        ),
        params,
    ).one_or_none():
        raise HTTPException(409, "This person is already a member.")
    # A new invitation replaces the previous one.
    tenant.conn.execute(
        text(
            "UPDATE invitations SET revoked_at = now() "
            "WHERE org_id = :o AND email = :e AND accepted_at IS NULL AND revoked_at IS NULL"
        ),
        params,
    )
    secret = new_token()
    try:
        row = tenant.conn.execute(
            text(
                "INSERT INTO invitations (org_id, email, role_code, token_hash, expires_at, invited_by) "
                "VALUES (:o, :e, :r, :h, now() + make_interval(days => :d), :by) "
                "RETURNING id, email, role_code AS role, expires_at"
            ),
            {
                **params,
                "r": body.role,
                "h": token_hash(secret),
                "d": settings.invitation_days,
                "by": tenant.user.id,
            },
        ).one()
    except IntegrityError as e:
        raise HTTPException(409, "This person was just invited by someone else.") from e
    tenant.audit("invitation.created", ("invitation", row.id), email=body.email, role=body.role)
    # The organization ID lets the accept endpoint set tenant context; the secret proves the invitation.
    link = f"{settings.web_origin}/accept-invitation#token={tenant.org_id}.{secret}"
    mailer: Mailer = request.app.state.mailer
    tasks.add_task(mailer.send, body.email, "You have been invited to an organization", f"Accept: {link}")
    return InvitationOut(**row._mapping)


@router.delete("/organizations/{org_id}/invitations/{invitation_id}", status_code=204)
def revoke_invitation(invitation_id: UUID, tenant: CanManageMembers) -> None:
    row = tenant.conn.execute(
        text(
            "UPDATE invitations SET revoked_at = now() WHERE org_id = :o AND id = :i "
            "AND accepted_at IS NULL AND revoked_at IS NULL RETURNING email"
        ),
        {"o": tenant.org_id, "i": invitation_id},
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "Not found.")
    tenant.audit("invitation.revoked", ("invitation", invitation_id), email=row.email)


@router.post("/invitations/accept")
def accept_invitation(body: AcceptIn, request: Request, user: User, db: Db) -> OrganizationOut:
    limit(db, "accept", str(user.id), times=20, minutes=60)
    invalid = HTTPException(400, "This invitation is not valid for your account, or has expired.")
    org_part, _, secret = body.token.partition(".")
    try:
        org_id = UUID(org_part)
    except ValueError as e:
        raise invalid from e
    with db.tenant(user_id=user.id, org_id=org_id) as conn:
        invitation = conn.execute(
            text(
                "UPDATE invitations i SET accepted_at = now() FROM organizations o "
                "WHERE i.org_id = :o AND i.token_hash = :h AND i.email = :e AND i.accepted_at IS NULL "
                "AND i.revoked_at IS NULL AND i.expires_at > now() AND o.id = i.org_id AND o.deleted_at IS NULL "
                "RETURNING i.id, i.role_code, o.name, o.slug"
            ),
            {"o": org_id, "h": token_hash(secret), "e": user.email},
        ).one_or_none()
        if invitation is None:
            raise invalid
        member_id = conn.execute(
            text(
                "INSERT INTO organization_members (org_id, user_id, role_code) VALUES (:o, :u, :r) "
                "ON CONFLICT (org_id, user_id) DO NOTHING RETURNING id"
            ),
            {"o": org_id, "u": user.id, "r": invitation.role_code},
        ).scalar_one_or_none()
        if member_id is None:
            raise HTTPException(409, "You are already a member.")
        audit.record(
            conn,
            org_id=org_id,
            actor_id=user.id,
            action="invitation.accepted",
            target=("member", member_id),
            ip=client_ip(request),
            role=invitation.role_code,
        )
    return OrganizationOut(id=org_id, name=invitation.name, slug=invitation.slug, role=invitation.role_code)


# ---------------------------------------------------------------- audit log


@router.get("/organizations/{org_id}/audit-log")
def read_audit_log(
    tenant: CanViewAudit, before: int | None = None, size: Annotated[int, Query(ge=1, le=200)] = 50
) -> list[AuditOut]:
    rows = tenant.conn.execute(
        text(
            "SELECT id, actor_id, action, target_kind, target_id, details, created_at FROM audit_logs "
            "WHERE org_id = :o AND (CAST(:b AS bigint) IS NULL OR id < :b) ORDER BY id DESC LIMIT :n"
        ),
        {"o": tenant.org_id, "b": before, "n": size},
    ).all()
    return [AuditOut(**r._mapping) for r in rows]
