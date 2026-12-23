"""Prices, spending limits, and the record of every attempt.

Before a call, its highest possible cost is reserved. After it, the reservation is replaced by the real cost.
A lock per organization makes check-and-reserve one step, so calls at the same moment cannot share the same money.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal
from uuid import UUID

from sqlalchemy import Connection, text

from abp.model_gateway.types import ModelRequest, ProviderCode, Usage

METRIC = "model_cost_usd"
MILLION = Decimal(1_000_000)
RESERVATION_MINUTES = 10  # longer than any call can take

Period = Literal["run", "day", "month"]


class CallRefused(Exception):
    """The platform did not make the call. The message is written for the person who asked."""


@dataclass(frozen=True)
class Caller:
    org_id: UUID
    workspace_id: UUID
    user_id: UUID
    purpose: Literal["trial", "agent"]
    task_id: UUID | None = None


@dataclass(frozen=True)
class Model:
    id: UUID
    provider: ProviderCode
    model_name: str
    display_name: str
    input_usd_per_mtok: Decimal
    output_usd_per_mtok: Decimal
    cached_input_usd_per_mtok: Decimal
    cache_write_usd_per_mtok: Decimal
    long_prompt_tokens: int | None
    long_input_multiplier: Decimal
    long_output_multiplier: Decimal

    @property
    def ref(self) -> str:
        return f"{self.provider}/{self.model_name}"

    def cost(self, usage: Usage) -> Decimal:
        is_long = self.long_prompt_tokens is not None and usage.input_tokens > self.long_prompt_tokens
        plain = usage.input_tokens - usage.cached_input_tokens - usage.cache_write_tokens
        sent = (
            plain * self.input_usd_per_mtok
            + usage.cached_input_tokens * self.cached_input_usd_per_mtok
            + usage.cache_write_tokens * self.cache_write_usd_per_mtok
        )
        made = usage.output_tokens * self.output_usd_per_mtok
        if is_long:
            sent, made = sent * self.long_input_multiplier, made * self.long_output_multiplier
        return (sent + made) / MILLION

    def highest_cost(self, request: ModelRequest) -> Decimal:
        """A token is never shorter than one byte, so the byte count cannot be too low for any provider."""
        texts = [request.system or "", *(m.text for m in request.messages)]
        most_input = sum(len(t.encode()) for t in texts) + 500 + 50 * len(request.messages)
        written = most_input if self.cache_write_usd_per_mtok > self.input_usd_per_mtok else 0
        return self.cost(Usage(most_input, request.max_output_tokens, cache_write_tokens=written))


def current_models(conn: Connection) -> dict[str, Model]:
    """Models that can be used today, at today's price, by `provider/name`."""
    rows = conn.execute(
        text(
            "SELECT id, provider, model_name, display_name, input_usd_per_mtok, output_usd_per_mtok, "
            "cached_input_usd_per_mtok, cache_write_usd_per_mtok, long_prompt_tokens, long_input_multiplier, "
            "long_output_multiplier FROM (SELECT DISTINCT ON (provider, model_name) * FROM models "
            "  WHERE price_effective_from <= (now() AT TIME ZONE 'UTC')::date "
            "  ORDER BY provider, model_name, price_effective_from DESC) m "
            "WHERE is_enabled ORDER BY provider, output_usd_per_mtok DESC"
        )
    )
    models = [Model(**r._mapping) for r in rows]
    return {m.ref: m for m in models}


@dataclass(frozen=True)
class Attempt:
    """A call that may now be made. Its cost is already set aside."""

    reservation_id: UUID
    model: Model
    amount: Decimal


@dataclass(frozen=True)
class Spent:
    day: Decimal
    month: Decimal


def spent(conn: Connection, workspace_id: UUID | None = None) -> Spent:
    """This UTC day and month, including calls still running. For one workspace, or all of them."""
    row = conn.execute(
        text(
            "SELECT coalesce(sum(usd) FILTER (WHERE at >= date_trunc('day', now(), 'UTC')), 0) AS day, "
            "coalesce(sum(usd), 0) AS month FROM ("
            "  SELECT cost_usd AS usd, created_at AS at, workspace_id FROM model_usage "
            "  WHERE created_at >= date_trunc('month', now(), 'UTC') "
            "  UNION ALL SELECT amount_usd, now(), workspace_id FROM model_reservations"
            ") u WHERE CAST(:ws AS uuid) IS NULL OR workspace_id = :ws"
        ),
        {"ws": workspace_id},
    ).one()
    return Spent(row.day, row.month)


def reserve(
    conn: Connection,
    caller: Caller,
    model: Model,
    request: ModelRequest,
    *,
    call_id: UUID,
    attempt: int,
    fallback_from: Model | None,
) -> Attempt:
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:org, 0))"), {"org": str(caller.org_id)})
    _settle_abandoned(conn)
    amount = model.highest_cost(request)
    _check_limits(conn, caller, amount)
    reservation_id = conn.execute(
        text(
            "INSERT INTO model_reservations (org_id, workspace_id, task_id, model_id, fallback_from_model_id, "
            "requested_by, purpose, call_id, attempt, amount_usd, expires_at) VALUES (:org, :ws, :task, :model, "
            ":fallback, :user, :purpose, :call, :attempt, :amount, now() + make_interval(mins => :mins)) RETURNING id"
        ),
        {
            "org": caller.org_id,
            "ws": caller.workspace_id,
            "task": caller.task_id,
            "model": model.id,
            "fallback": fallback_from.id if fallback_from else None,
            "user": caller.user_id,
            "purpose": caller.purpose,
            "call": call_id,
            "attempt": attempt,
            "amount": amount,
            "mins": RESERVATION_MINUTES,
        },
    ).scalar_one()
    return Attempt(reservation_id, model, amount)


def _check_limits(conn: Connection, caller: Caller, amount: Decimal) -> None:
    rows = conn.execute(
        text(
            "SELECT workspace_id, period, limit_value FROM execution_limits "
            "WHERE metric = :metric AND (workspace_id IS NULL OR workspace_id = :ws)"
        ),
        {"metric": METRIC, "ws": caller.workspace_id},
    ).all()
    if not any(r.workspace_id is None and r.period == "month" for r in rows):
        raise CallRefused("Set a monthly spending limit for the organization first.")
    organization, workspace = spent(conn), spent(conn, caller.workspace_id)
    for row in rows:
        whose = "workspace's" if row.workspace_id else "organization's"
        if row.period == "run":
            used, name = _spent_on_task(conn, caller.task_id), f"{whose} limit for one run"
        else:
            totals = workspace if row.workspace_id else organization
            used = getattr(totals, row.period)
            name = f"{whose} {'daily' if row.period == 'day' else 'monthly'} limit"
        _fits(amount, used, row.limit_value, name)
    if caller.task_id:
        budget = conn.execute(
            text("SELECT budget_usd FROM tasks WHERE id = :t"), {"t": caller.task_id}
        ).scalar_one()
        _fits(amount, _spent_on_task(conn, caller.task_id), budget, "task's budget")


def _fits(amount: Decimal, used: Decimal, limit: Decimal, name: str) -> None:
    if used + amount > limit:
        left = max(limit - used, Decimal(0))
        raise CallRefused(
            f"Not sent: this could cost up to ${amount:.4f}, and ${left:.4f} is left of the {name}."
        )


def _spent_on_task(conn: Connection, task_id: UUID | None) -> Decimal:
    if task_id is None:
        return Decimal(0)
    return conn.execute(
        text(
            "SELECT coalesce((SELECT sum(cost_usd) FROM model_usage WHERE task_id = :t), 0) "
            "+ coalesce((SELECT sum(amount_usd) FROM model_reservations WHERE task_id = :t), 0)"
        ),
        {"t": task_id},
    ).scalar_one()


# Turns reservations into permanent records.
_SETTLE = """
WITH done AS (DELETE FROM model_reservations WHERE {which} RETURNING *)
INSERT INTO model_usage (org_id, workspace_id, task_id, model_id, fallback_from_model_id, requested_by, purpose,
  call_id, attempt, credential_source, input_tokens, output_tokens, cached_input_tokens, cache_write_tokens,
  cost_usd, cost_is_estimate, latency_ms, outcome, error_code, provider_request_id)
SELECT org_id, workspace_id, task_id, model_id, fallback_from_model_id, requested_by, purpose, call_id, attempt,
  'customer', :input, :output, :cached, :written, coalesce(CAST(:cost AS numeric), amount_usd), CAST(:cost AS numeric) IS NULL,
  :latency, :outcome, :error, :request_id FROM done RETURNING cost_usd
"""
Outcome = Literal["ok", "refused", "rate_limited", "error", "timeout", "unknown"]


def settle(
    conn: Connection,
    attempt: Attempt,
    outcome: Outcome,
    *,
    cost: Decimal | None,
    latency_ms: int,
    usage: Usage | None = None,
    error: str | None = None,
    request_id: str | None = None,
) -> Decimal:
    """Records what happened. Without a known cost, the whole reservation counts as spent."""
    used = usage or Usage(0, 0)
    recorded = conn.execute(
        text(_SETTLE.format(which="id = :id")),
        {
            "id": attempt.reservation_id,
            "input": used.input_tokens,
            "output": used.output_tokens,
            "cached": used.cached_input_tokens,
            "written": used.cache_write_tokens,
            "cost": cost,
            "latency": latency_ms,
            "outcome": outcome,
            "error": error,
            "request_id": request_id,
        },
    ).scalar_one_or_none()
    # Nothing to settle means the call outlived its reservation and was already counted at its highest cost.
    return attempt.amount if recorded is None else recorded


def _settle_abandoned(conn: Connection) -> None:
    """Calls whose process died. They may have been charged, so they count at their highest cost."""
    conn.execute(
        text(_SETTLE.format(which="expires_at < now()")),
        {
            "input": 0,
            "output": 0,
            "cached": 0,
            "written": 0,
            "cost": None,
            "latency": 0,
            "outcome": "unknown",
            "error": "abandoned",
            "request_id": None,
        },
    )
