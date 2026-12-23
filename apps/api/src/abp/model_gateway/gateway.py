import random
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import Connection, text

from abp.core.db import Database
from abp.integrations import connections
from abp.integrations.vault import Vault
from abp.model_gateway import budget
from abp.model_gateway.budget import Attempt, Caller, CallRefused, Model
from abp.model_gateway.types import (
    FailureKind,
    ModelProvider,
    ModelReply,
    ModelRequest,
    ProviderCode,
    ProviderError,
    Usage,
)

RETRYABLE: frozenset[FailureKind] = frozenset({"rate_limited", "unavailable", "timeout"})
MAX_ATTEMPTS = 3  # per model
LONGEST_WAIT = 20.0  # seconds

EXPLAIN: dict[FailureKind, str] = {
    "rate_limited": "The provider is limiting how often this key may be used. Try again in a few minutes.",
    "unavailable": "The provider is not available right now. Try again in a few minutes.",
    "timeout": "The provider took too long to answer. The call may still have been charged.",
    "bad_key": "The provider did not accept this key. Check it, or create a new one with the provider.",
    "no_credit": "The provider says this account has no credit left. Add credit with the provider.",
    "no_model": "This key cannot use this model. Check the model's availability with the provider.",
    "rejected": "The provider rejected the request.",
    "refused": "The provider's safety rules blocked this request.",
}


class CallFailed(Exception):
    def __init__(self, kind: FailureKind) -> None:
        super().__init__(EXPLAIN[kind])
        self.kind: FailureKind = kind


@dataclass(frozen=True)
class Completion:
    text: str
    model: Model
    usage: Usage
    cost_usd: Decimal  # all attempts of this call together
    latency_ms: int
    attempts: int
    refused: bool
    truncated: bool


class ModelGateway:
    def __init__(
        self,
        db: Database,
        vault: Vault,
        providers: Mapping[ProviderCode, ModelProvider],
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.db, self.vault, self.providers, self.sleep = db, vault, providers, sleep

    def complete(self, caller: Caller, request: ModelRequest, model: str, *fallbacks: str) -> Completion:
        """Asks `model`, then each of `fallbacks` in turn if the one before stays unavailable.

        Raises CallRefused if the platform's own rules stop the call, and CallFailed if no model answered.
        A refusal by a model is an answer, not a reason to ask another provider.
        """
        call_id, count, total = uuid4(), 0, Decimal(0)
        first: Model | None = None
        failure: FailureKind = "unavailable"
        latest: Model | None = None
        for ref in (model, *fallbacks):
            for retry in range(MAX_ATTEMPTS):
                attempt, connection_id, key = self._prepare(caller, request, ref, call_id, count + 1, first)
                count, latest = count + 1, attempt.model
                started = time.monotonic()
                try:
                    reply = self.providers[attempt.model.provider].complete(
                        key, attempt.model.model_name, request
                    )
                except ProviderError as e:
                    failure = e.kind
                    total += self._record_failure(caller, attempt, connection_id, e, _since(started))
                    if e.kind == "refused":
                        reply = ModelReply("", Usage(0, 0), refused=True)
                        return _completion(attempt, reply, total, _since(started), count)
                    if e.kind not in RETRYABLE:
                        raise CallFailed(e.kind) from None
                    wait = e.retry_after if e.retry_after is not None else 2.0**retry
                    if retry + 1 < MAX_ATTEMPTS and wait <= LONGEST_WAIT:
                        self.sleep(wait + random.uniform(0, 0.5))  # noqa: S311 - spreads out retries
                        continue
                    break
                except Exception:
                    # An answer we could not read. It was probably charged.
                    unreadable = ProviderError("unavailable", maybe_billed=True)
                    self._record_failure(caller, attempt, connection_id, unreadable, _since(started))
                    raise
                latency = _since(started)
                total += self._record_reply(caller, attempt, connection_id, reply, latency)
                return _completion(attempt, reply, total, latency, count)
            first = first or latest
        raise CallFailed(failure)

    def check_key(self, caller: Caller, provider: ProviderCode) -> connections.Health:
        """Asks the provider whether the stored key works. Free of charge."""
        with self.db.tenant(user_id=caller.user_id, org_id=caller.org_id) as conn:
            found = connections.read_key(conn, self.vault, caller.org_id, caller.workspace_id, provider)
        if found is None:
            raise CallRefused("There is no key for this provider.")
        connection_id, key = found
        try:
            self.providers[provider].check_key(key)
        except ProviderError as e:
            if e.kind in RETRYABLE:  # says nothing about the key
                raise CallFailed(e.kind) from None
            health: connections.Health = "failing"
        else:
            health = "healthy"
        with self.db.tenant(user_id=caller.user_id, org_id=caller.org_id) as conn:
            connections.set_health(conn, caller.org_id, connection_id, health)
        return health

    def _prepare(
        self,
        caller: Caller,
        request: ModelRequest,
        ref: str,
        call_id: UUID,
        number: int,
        fallback_from: Model | None,
    ) -> tuple[Attempt, UUID, str]:
        """Checks the rules and sets the money aside. No transaction stays open while the provider works."""
        with self.db.tenant(user_id=caller.user_id, org_id=caller.org_id) as conn:
            model = budget.current_models(conn).get(ref)
            if model is None or ref not in approved_models(conn, caller.workspace_id):
                raise CallRefused("This model is not approved for this workspace.")
            found = connections.read_key(conn, self.vault, caller.org_id, caller.workspace_id, model.provider)
            if found is None:
                raise CallRefused(f"Add a key before using {model.display_name}.")
            attempt = budget.reserve(
                conn, caller, model, request, call_id=call_id, attempt=number, fallback_from=fallback_from
            )
        return attempt, *found

    def _record_failure(
        self, caller: Caller, attempt: Attempt, connection_id: UUID, e: ProviderError, latency_ms: int
    ) -> Decimal:
        outcomes: dict[FailureKind, budget.Outcome] = {
            "rate_limited": "rate_limited",
            "timeout": "timeout",
            "refused": "refused",
        }
        with self.db.tenant(user_id=caller.user_id, org_id=caller.org_id) as conn:
            if e.kind in ("bad_key", "no_credit"):
                connections.set_health(conn, caller.org_id, connection_id, "failing")
            return budget.settle(
                conn,
                attempt,
                outcomes.get(e.kind, "error"),
                cost=None if e.maybe_billed else Decimal(0),
                latency_ms=latency_ms,
                error=e.kind,
            )

    def _record_reply(
        self, caller: Caller, attempt: Attempt, connection_id: UUID, reply: ModelReply, latency_ms: int
    ) -> Decimal:
        with self.db.tenant(user_id=caller.user_id, org_id=caller.org_id) as conn:
            connections.set_health(conn, caller.org_id, connection_id, "healthy")
            return budget.settle(
                conn,
                attempt,
                "refused" if reply.refused else "ok",
                cost=attempt.model.cost(reply.usage) if reply.billed else Decimal(0),
                latency_ms=latency_ms,
                usage=reply.usage,
                request_id=reply.request_id,
            )


def approved_models(conn: Connection, workspace_id: UUID) -> set[str]:
    return set(
        conn.execute(
            text(
                "SELECT m.provider || '/' || m.model_name FROM workspace_models m "
                "JOIN workspaces w ON w.id = m.workspace_id "
                "WHERE m.workspace_id = :ws AND w.deleted_at IS NULL"
            ),
            {"ws": workspace_id},
        ).scalars()
    )


def _completion(
    attempt: Attempt, reply: ModelReply, total: Decimal, latency_ms: int, attempts: int
) -> Completion:
    return Completion(
        text=reply.text,
        model=attempt.model,
        usage=reply.usage,
        cost_usd=total,
        latency_ms=latency_ms,
        attempts=attempts,
        refused=reply.refused,
        truncated=reply.truncated,
    )


def _since(started: float) -> int:
    return round((time.monotonic() - started) * 1000)
