from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr, StringConstraints
from sqlalchemy import Connection, text

from abp.core.db import Database
from abp.core.ratelimit import limit
from abp.integrations import connections
from abp.model_gateway import budget
from abp.model_gateway.budget import METRIC, Caller, CallRefused, Period
from abp.model_gateway.gateway import CallFailed, ModelGateway, approved_models
from abp.model_gateway.types import Message, ModelRequest, ProviderCode
from abp.permissions import Db, Member, Tenant, member_with, tenant_with

router = APIRouter(tags=["AI models"])

CanManageKeys = Annotated[Tenant, tenant_with("integrations.manage")]
CanUseKeys = Annotated[Member, member_with("integrations.manage")]
CanManageLimits = Annotated[Tenant, tenant_with("org.manage")]

WORKSPACE = "/organizations/{org_id}/workspaces/{workspace_id}"
TRIAL_OUTPUT_TOKENS = 2_000


def get_gateway(request: Request) -> ModelGateway:
    return request.app.state.gateway


Gateway = Annotated[ModelGateway, Depends(get_gateway)]


class KeyIn(BaseModel):
    key: SecretStr


class KeyOut(BaseModel):
    hint: str  # the last four characters
    health: connections.Health
    last_checked_at: datetime | None
    added_at: datetime


class ProviderOut(BaseModel):
    code: ProviderCode
    name: str
    key: KeyOut | None


class ModelOut(BaseModel):
    ref: str
    provider: ProviderCode
    name: str
    input_usd_per_mtok: Decimal
    output_usd_per_mtok: Decimal
    long_prompt_tokens: int | None
    approved: bool


class SetupOut(BaseModel):
    providers: list[ProviderOut]
    models: list[ModelOut]


class ModelsIn(BaseModel):
    models: Annotated[list[Annotated[str, StringConstraints(max_length=100)]], Field(max_length=50)]


class LimitIn(BaseModel):
    workspace_id: UUID | None = None
    period: Period
    limit_usd: Annotated[Decimal, Field(ge=0, le=1_000_000, decimal_places=2)] | None  # null removes it


class LimitOut(BaseModel):
    workspace_id: UUID | None
    period: Period
    limit_usd: Decimal
    spent_usd: Decimal | None  # null for "run", which starts again with every run


class TrialIn(BaseModel):
    model: Annotated[str, StringConstraints(max_length=100)]
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4_000)]


class TrialOut(BaseModel):
    text: str
    model: str
    refused: bool
    truncated: bool
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    latency_ms: int
    attempts: int


class ModelUsageOut(BaseModel):
    model: str
    calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal


class CallOut(BaseModel):
    id: UUID
    created_at: datetime
    model: str
    workspace: str
    requested_by: UUID | None
    fallback_from: str | None
    attempt: int
    outcome: budget.Outcome
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    cost_is_estimate: bool
    latency_ms: int


class UsageOut(BaseModel):
    month_usd: Decimal
    by_model: list[ModelUsageOut]
    recent: list[CallOut]


# ---------------------------------------------------------------- keys


@router.get(WORKSPACE + "/ai")
def get_setup(workspace_id: UUID, tenant: CanManageKeys) -> SetupOut:
    _require_workspace(tenant.conn, workspace_id)
    rows = tenant.conn.execute(
        text(
            "SELECT i.code, i.name, s.display_hint AS hint, c.health, c.last_checked_at, c.created_at AS added_at "
            "FROM integrations i LEFT JOIN (integration_connections c JOIN secrets s ON s.id = c.secret_id) "
            "ON c.integration_code = i.code AND c.workspace_id = :ws AND c.deleted_at IS NULL "
            "WHERE i.code IN ('anthropic', 'openai', 'google') ORDER BY i.name"
        ),
        {"ws": workspace_id},
    ).all()
    approved = approved_models(tenant.conn, workspace_id)
    return SetupOut(
        providers=[
            ProviderOut(
                code=r.code,
                name=r.name,
                key=KeyOut(
                    hint=r.hint, health=r.health, last_checked_at=r.last_checked_at, added_at=r.added_at
                )
                if r.hint
                else None,
            )
            for r in rows
        ],
        models=[
            ModelOut(
                ref=ref,
                provider=m.provider,
                name=m.display_name,
                input_usd_per_mtok=m.input_usd_per_mtok,
                output_usd_per_mtok=m.output_usd_per_mtok,
                long_prompt_tokens=m.long_prompt_tokens,
                approved=ref in approved,
            )
            for ref, m in budget.current_models(tenant.conn).items()
        ],
    )


@router.put(WORKSPACE + "/ai/keys/{provider}", status_code=204)
def save_key(
    workspace_id: UUID, provider: ProviderCode, body: KeyIn, tenant: CanManageKeys, gateway: Gateway
) -> None:
    _require_workspace(tenant.conn, workspace_id, to_change=True)
    key = _plausible_key(provider, body.key.get_secret_value())
    replaced = connections.save_key(tenant.conn, gateway.vault, tenant.org_id, workspace_id, provider, key)
    tenant.audit(
        "ai_key.replaced" if replaced else "ai_key.added", ("workspace", workspace_id), provider=provider
    )


@router.post(WORKSPACE + "/ai/keys/{provider}/check")
def check_key(
    workspace_id: UUID, provider: ProviderCode, member: CanUseKeys, gateway: Gateway, db: Db
) -> dict[Literal["health"], connections.Health]:
    limit(db, "check-ai-key", str(member.user.id), times=20, minutes=10)
    try:
        return {"health": gateway.check_key(_caller(db, member, workspace_id), provider)}
    except CallRefused as e:
        raise HTTPException(404, str(e)) from None
    except CallFailed as e:
        raise HTTPException(502, str(e)) from None


@router.delete(WORKSPACE + "/ai/keys/{provider}", status_code=204)
def delete_key(workspace_id: UUID, provider: ProviderCode, tenant: CanManageKeys) -> None:
    if not connections.remove_key(tenant.conn, tenant.org_id, workspace_id, provider):
        raise HTTPException(404, "There is no key for this provider.")
    tenant.audit("ai_key.removed", ("workspace", workspace_id), provider=provider)


def _plausible_key(provider: ProviderCode, raw: str) -> str:
    """Catches paste mistakes, above all a key that would be sent to a different company."""
    key = raw.strip()
    if not (20 <= len(key) <= 500 and key.isascii() and key.isprintable() and " " not in key):
        raise HTTPException(422, "This does not look like an API key. Copy the whole key and try again.")
    if key.startswith("sk-ant-admin"):
        raise HTTPException(422, "This is an Anthropic admin key. Use an ordinary API key instead.")
    owner = "anthropic" if key.startswith("sk-ant-") else "openai" if key.startswith("sk-") else None
    if owner not in (None, provider) or (provider == "anthropic" and owner is None):
        raise HTTPException(422, "This key looks like it belongs to a different provider.")
    return key


# ---------------------------------------------------------------- approved models


@router.put(WORKSPACE + "/ai/models", status_code=204)
def approve_models(workspace_id: UUID, body: ModelsIn, tenant: CanManageKeys) -> None:
    _require_workspace(tenant.conn, workspace_id, to_change=True)
    wanted, known = set(body.models), budget.current_models(tenant.conn)
    if not wanted <= known.keys():
        raise HTTPException(422, "One of these models is not available.")
    before = approved_models(tenant.conn, workspace_id)
    if wanted == before:
        return
    tenant.conn.execute(text("DELETE FROM workspace_models WHERE workspace_id = :ws"), {"ws": workspace_id})
    if wanted:
        tenant.conn.execute(
            text(
                "INSERT INTO workspace_models (org_id, workspace_id, provider, model_name, approved_by) "
                "VALUES (:org, :ws, :provider, :name, :user)"
            ),
            [
                {
                    "org": tenant.org_id,
                    "ws": workspace_id,
                    "provider": known[ref].provider,
                    "name": known[ref].model_name,
                    "user": tenant.user.id,
                }
                for ref in sorted(wanted)
            ],
        )
    tenant.audit(
        "ai_models.changed",
        ("workspace", workspace_id),
        added=[known[r].display_name for r in sorted(wanted - before)],
        removed=[known[r].display_name if r in known else r for r in sorted(before - wanted)],
    )


# ---------------------------------------------------------------- limits and usage


@router.get("/organizations/{org_id}/ai-limits")
def list_limits(tenant: CanManageLimits) -> list[LimitOut]:
    rows = tenant.conn.execute(
        text(
            "SELECT l.workspace_id, l.period, l.limit_value FROM execution_limits l "
            "LEFT JOIN workspaces w ON w.id = l.workspace_id "
            "WHERE l.metric = :m AND w.deleted_at IS NULL "
            "ORDER BY w.name NULLS FIRST, l.workspace_id, l.period DESC"
        ),
        {"m": METRIC},
    ).all()
    totals = {ws: budget.spent(tenant.conn, ws) for ws in {r.workspace_id for r in rows}}
    return [
        LimitOut(
            workspace_id=r.workspace_id,
            period=r.period,
            limit_usd=r.limit_value,
            spent_usd=None if r.period == "run" else getattr(totals[r.workspace_id], r.period),
        )
        for r in rows
    ]


@router.put("/organizations/{org_id}/ai-limits", status_code=204)
def set_limit(body: LimitIn, tenant: CanManageLimits) -> None:
    if body.workspace_id:
        _require_workspace(tenant.conn, body.workspace_id)
    params = {
        "org": tenant.org_id,
        "ws": body.workspace_id,
        "m": METRIC,
        "period": body.period,
        "value": body.limit_usd,
    }
    if body.limit_usd is None:
        changed = tenant.conn.execute(
            text(
                "DELETE FROM execution_limits WHERE workspace_id IS NOT DISTINCT FROM CAST(:ws AS uuid) "
                "AND metric = :m AND period = :period"
            ),
            params,
        ).rowcount
    else:
        changed = tenant.conn.execute(
            text(
                "INSERT INTO execution_limits (org_id, workspace_id, metric, period, limit_value) "
                "VALUES (:org, :ws, :m, :period, :value) "
                "ON CONFLICT (org_id, workspace_id, metric, period) DO UPDATE SET limit_value = excluded.limit_value "
                "WHERE execution_limits.limit_value <> excluded.limit_value"
            ),
            params,
        ).rowcount
    if changed:
        target = ("workspace", body.workspace_id) if body.workspace_id else ("organization", tenant.org_id)
        tenant.audit("ai_limit.changed", target, period=body.period, limit_usd=body.limit_usd)


@router.get("/organizations/{org_id}/ai-usage")
def get_usage(tenant: CanManageKeys) -> UsageOut:
    by_model = tenant.conn.execute(
        text(
            "SELECT m.display_name AS model, count(*) AS calls, sum(u.input_tokens) AS input_tokens, "
            "sum(u.output_tokens) AS output_tokens, sum(u.cost_usd) AS cost_usd "
            "FROM model_usage u JOIN models m ON m.id = u.model_id "
            "WHERE u.created_at >= date_trunc('month', now(), 'UTC') "
            "GROUP BY m.provider, m.model_name, m.display_name ORDER BY cost_usd DESC, model"
        )
    ).all()
    recent = tenant.conn.execute(
        text(
            "SELECT u.id, u.created_at, m.display_name AS model, w.name AS workspace, u.requested_by, "
            "f.display_name AS fallback_from, u.attempt, u.outcome, u.input_tokens, u.output_tokens, "
            "u.cost_usd, u.cost_is_estimate, u.latency_ms "
            "FROM model_usage u JOIN models m ON m.id = u.model_id JOIN workspaces w ON w.id = u.workspace_id "
            "LEFT JOIN models f ON f.id = u.fallback_from_model_id "
            "ORDER BY u.created_at DESC, u.attempt DESC LIMIT 25"
        )
    ).all()
    return UsageOut(
        month_usd=budget.spent(tenant.conn).month,
        by_model=[ModelUsageOut(**r._mapping) for r in by_model],
        recent=[CallOut(**r._mapping) for r in recent],
    )


# ---------------------------------------------------------------- trying a model


@router.post(WORKSPACE + "/ai/try")
def try_model(workspace_id: UUID, body: TrialIn, member: CanUseKeys, gateway: Gateway, db: Db) -> TrialOut:
    """Makes a real call that costs real money, charged to the workspace's own key."""
    limit(db, "try-ai-model", str(member.user.id), times=30, minutes=10)
    request = ModelRequest(
        (Message("user", body.prompt),), max_output_tokens=TRIAL_OUTPUT_TOKENS, effort="low"
    )
    try:
        done = gateway.complete(_caller(db, member, workspace_id), request, body.model)
    except CallRefused as e:
        raise HTTPException(409, str(e)) from None
    except CallFailed as e:
        raise HTTPException(502, str(e)) from None
    return TrialOut(
        text=done.text,
        model=done.model.display_name,
        refused=done.refused,
        truncated=done.truncated,
        input_tokens=done.usage.input_tokens,
        output_tokens=done.usage.output_tokens,
        cost_usd=done.cost_usd,
        latency_ms=done.latency_ms,
        attempts=done.attempts,
    )


def _caller(db: Database, member: Member, workspace_id: UUID) -> Caller:
    with db.tenant(user_id=member.user.id, org_id=member.org_id) as conn:
        _require_workspace(conn, workspace_id)
    return Caller(member.org_id, workspace_id, member.user.id, "trial")


def _require_workspace(conn: Connection, workspace_id: UUID, *, to_change: bool = False) -> None:
    """With `to_change`, people changing the same workspace wait for each other."""
    lock = " FOR UPDATE" if to_change else ""
    found = conn.execute(
        text(f"SELECT 1 FROM workspaces WHERE id = :ws AND deleted_at IS NULL{lock}"),  # noqa: S608
        {"ws": workspace_id},
    ).scalar_one_or_none()
    if not found:
        raise HTTPException(404, "Not found.")
