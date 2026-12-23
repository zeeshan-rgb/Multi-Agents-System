import base64
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import httpx2
import psycopg
import pytest
from fastapi import FastAPI

from abp.core.config import Settings
from abp.integrations.vault import Vault, VaultError
from abp.main import create_app
from abp.model_gateway import budget
from abp.model_gateway.budget import Caller, CallRefused, Model
from abp.model_gateway.gateway import CallFailed, ModelGateway
from abp.model_gateway.types import Message, ModelRequest, Usage
from tests.conftest import People, Person
from tests.fake_providers import BAD_KEYS, GOOD_KEYS, FakeProviders, anthropic_reply, error

SONNET, HAIKU, OPUS = (f"anthropic/claude-{m}" for m in ("sonnet-5-6", "haiku-5-5", "opus-5-6"))
GPT, GEMINI = "openai/gpt-6.2-sol", "google/gemini-4-neon"
HI = ModelRequest((Message("user", "Hi"),), max_output_tokens=2_000, effort="low")


class Office:
    """An organization whose owner sets up AI."""

    def __init__(self, person: Person, gateway: ModelGateway) -> None:
        self.person, self.gateway = person, gateway
        self.org = person.new_org()
        self.ws = person.client.get(f"/organizations/{self.org}/workspaces").json()[0]["id"]
        self.base = f"/organizations/{self.org}"
        self.ai = f"{self.base}/workspaces/{self.ws}/ai"
        user = UUID(person.client.get("/me").json()["id"])
        self.caller = Caller(UUID(self.org), UUID(self.ws), user, "agent")

    def send(self, method: str, url: str, body: Any = None, *, expect: int = 204) -> Any:
        response = self.person.client.request(method, url, json=body)
        assert response.status_code == expect, response.text
        return response.json() if response.content else None

    def key(self, provider: str = "anthropic", value: str | None = None) -> None:
        self.send("PUT", f"{self.ai}/keys/{provider}", {"key": value or GOOD_KEYS[provider]})

    def approve(self, *models: str) -> None:
        self.send("PUT", f"{self.ai}/models", {"models": models})

    def cap(self, usd: str | None, period: str = "month", *, workspace: bool = False) -> None:
        body = {"period": period, "limit_usd": usd, "workspace_id": self.ws if workspace else None}
        self.send("PUT", f"{self.base}/ai-limits", body)

    def ready(self, *models: str, usd: str = "10") -> "Office":
        for provider in {m.split("/")[0] for m in models}:
            self.key(provider)
        self.approve(*models)
        self.cap(usd)
        return self

    def trial(self, model: str = SONNET, *, expect: int = 200) -> Any:
        return self.send("POST", f"{self.ai}/try", {"model": model, "prompt": "Hi"}, expect=expect)

    def usage(self) -> Any:
        return self.send("GET", f"{self.base}/ai-usage", expect=200)

    def health(self) -> dict[str, str]:
        setup = self.send("GET", self.ai, expect=200)
        return {p["code"]: p["key"]["health"] for p in setup["providers"] if p["key"]}


@pytest.fixture
def gateway(shared_app: FastAPI) -> ModelGateway:
    shared_app.state.gateway.sleep = lambda seconds: None
    return shared_app.state.gateway


@pytest.fixture
def office(people: People, gateway: ModelGateway, ai: FakeProviders) -> Callable[[], Office]:
    return lambda: Office(people.join("owner"), gateway)


# ---------------------------------------------------------------- keys


def test_key_is_encrypted_and_never_shown_again(
    office: Callable[[], Office], admin: psycopg.Connection[Any], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    o = office()
    o.key("openai")
    o.key("openai", BAD_KEYS["openai"])  # replaces the first
    o.approve(GPT)
    o.cap("5")
    seen = [o.trial(GPT, expect=502), o.send("POST", f"{o.ai}/keys/openai/check", expect=200)]
    assert seen[1] == {"health": "failing"}
    setup = o.send("GET", o.ai, expect=200)
    assert next(p for p in setup["providers"] if p["code"] == "openai")["key"]["hint"] == "YYYY"
    seen += [setup, o.usage(), o.send("GET", f"{o.base}/audit-log", expect=200)]
    seen += [o.send("PUT", f"{o.ai}/keys/google", {"key": BAD_KEYS["openai"]}, expect=422)]
    rows = admin.execute("SELECT * FROM secrets WHERE org_id = %s", (o.org,)).fetchall()
    assert len(rows) == 1, "the replaced key must be gone"
    for key in (GOOD_KEYS["openai"], BAD_KEYS["openai"]):
        for place in (str(seen), caplog.text, repr(o.gateway.vault), str(rows)):
            assert key not in place
        assert not any(key.encode() in bytes(v) for v in rows[0] if isinstance(v, bytes))
    o.send("DELETE", f"{o.ai}/keys/openai")
    assert admin.execute("SELECT count(*) FROM secrets WHERE org_id = %s", (o.org,)).fetchone() == (0,)
    o.send("DELETE", f"{o.ai}/keys/openai", expect=404)
    actions = [e["action"] for e in o.send("GET", f"{o.base}/audit-log", expect=200)]
    assert {"ai_key.added", "ai_key.replaced", "ai_key.removed", "ai_limit.changed"} <= set(actions)


def test_deleting_a_workspace_deletes_its_keys(
    office: Callable[[], Office], admin: psycopg.Connection[Any]
) -> None:
    o = office()
    second = o.send("POST", f"{o.base}/workspaces", {"name": "Second"}, expect=201)["id"]
    url = f"{o.base}/workspaces/{second}"
    for provider, key in GOOD_KEYS.items():
        o.send("PUT", f"{url}/ai/keys/{provider}", {"key": key})
    o.send("DELETE", url)
    assert admin.execute("SELECT count(*) FROM secrets WHERE org_id = %s", (o.org,)).fetchone() == (0,)
    o.send("PUT", f"{url}/ai/keys/openai", {"key": GOOD_KEYS["openai"]}, expect=404)


def test_stored_keys_cannot_be_moved_between_organizations(
    office: Callable[[], Office], admin: psycopg.Connection[Any], ai: FakeProviders
) -> None:
    ada, eve = office().ready(SONNET), office().ready(SONNET)
    admin.execute(
        "UPDATE secrets t SET ciphertext = s.ciphertext, wrapped_key = s.wrapped_key "
        "FROM secrets s WHERE t.org_id = %s AND s.org_id = %s",
        (eve.org, ada.org),
    )
    with pytest.raises(VaultError):
        eve.gateway.complete(eve.caller, HI, SONNET)
    assert ai.requests == []


def test_master_keys_can_be_rotated(
    office: Callable[[], Office], admin: psycopg.Connection[Any], tmp_path: Any
) -> None:
    file = tmp_path / "keys.txt"
    lines = [f"k{n}:{base64.b64encode(bytes([n]) * 32).decode()}" for n in (1, 2)]
    file.write_text(lines[0])
    old = Vault.load(file)
    o = office()
    with o.gateway.db.tenant(user_id=o.caller.user_id, org_id=o.caller.org_id) as conn:
        secret = old.store(conn, o.caller.org_id, "the secret value")
        file.write_text("\n".join(reversed(lines)))
        both = Vault.load(file)
        assert both.reveal(conn, o.caller.org_id, secret) == "the secret value"
        newer = both.store(conn, o.caller.org_id, "another value")
        with pytest.raises(VaultError, match="k2"):
            old.reveal(conn, o.caller.org_id, newer)


def test_app_refuses_to_start_without_a_usable_key_file(settings: Settings, tmp_path: Any) -> None:
    file = tmp_path / "keys.txt"
    short = base64.b64encode(b"too short").decode()
    good = base64.b64encode(b"x" * 32).decode()
    for content in (None, "", "no separator", f"k1:{short}", f"k1:{good}\nk1:{good}"):
        if content is not None:
            file.write_text(content)
        with pytest.raises(VaultError) as caught:
            create_app(settings.model_copy(update={"secret_keys_file": file}))
        assert good not in str(caught.value)


def test_pasted_keys_are_checked_for_mistakes(office: Callable[[], Office]) -> None:
    o = office()
    wrong = {
        "anthropic": ["short", GOOD_KEYS["openai"], GOOD_KEYS["google"], "sk-ant-admin01-" + "x" * 30],
        "openai": [GOOD_KEYS["anthropic"], "sk-proj-has a space in the middle"],
        "google": [GOOD_KEYS["openai"], GOOD_KEYS["anthropic"]],
    }
    for provider, keys in wrong.items():
        for key in keys:
            answer = o.send("PUT", f"{o.ai}/keys/{provider}", {"key": key}, expect=422)
            assert key not in str(answer)
    assert o.health() == {}
    o.key("anthropic", f"  {GOOD_KEYS['anthropic']}\n")
    assert o.send("POST", f"{o.ai}/keys/anthropic/check", expect=200) == {"health": "healthy"}


def test_who_may_manage_ai(people: People, office: Callable[[], Office]) -> None:
    o = office().ready(SONNET)
    admin_, analyst, viewer = (people.add(o.person, o.org, r) for r in ("admin", "analyst", "viewer"))
    trial = {"model": SONNET, "prompt": "Hi"}
    for person in (analyst, viewer):
        assert person.client.get(o.ai).status_code == 403
        assert person.client.post(f"{o.ai}/try", json=trial).status_code == 403
        assert person.client.get(f"{o.base}/ai-usage").status_code == 403
    assert admin_.client.post(f"{o.ai}/try", json=trial).status_code == 200


# ---------------------------------------------------------------- prices


def test_prices_match_the_published_ones(gateway: ModelGateway, office: Callable[[], Office]) -> None:
    o = office()
    with gateway.db.tenant(user_id=o.caller.user_id, org_id=o.caller.org_id) as conn:
        models = budget.current_models(conn)
    assert len(models) == 11
    million = 1_000_000
    # Plain input, cached input, cache writes and output, worked out by hand from the price lists.
    assert models[OPUS].cost(Usage(million, million)) == Decimal("24")
    assert models[OPUS].cost(Usage(million, 0, cached_input_tokens=million)) == Decimal("0.20")
    assert models[OPUS].cost(Usage(million, 0, cache_write_tokens=million)) == Decimal("5")
    assert models[SONNET].cost(Usage(1000, 200, 300, 100)) == Decimal("0.00348")
    # A long prompt makes the whole request dearer, not only the part above the threshold.
    assert models[HAIKU].cost(Usage(100_000, 1000)) == Decimal("0.0105")
    assert models[HAIKU].cost(Usage(100_001, 1000)) == Decimal("0.0525005")
    assert models[GPT].cost(Usage(272_000, 1000)) == Decimal("0.554")
    assert models[GPT].cost(Usage(300_000, 1000)) == Decimal("1.215")
    assert models[GEMINI].cost(Usage(1000, 1000)) == Decimal("0.018")


def test_a_new_price_starts_on_its_date(
    office: Callable[[], Office], admin: psycopg.Connection[Any], ai: FakeProviders
) -> None:
    o = office().ready(HAIKU)
    copy = (
        "INSERT INTO models (provider, model_name, display_name, input_usd_per_mtok, output_usd_per_mtok, "
        "cached_input_usd_per_mtok, cache_write_usd_per_mtok, price_effective_from, price_checked_on) "
        "VALUES ('anthropic', 'claude-haiku-5-5', 'Claude Haiku 5.5', 100, 100, 100, 100, "
        "current_date + %s, current_date) RETURNING id"
    )
    ids = [admin.execute(copy, (2,)).fetchone()]
    before = Decimal(o.trial(HAIKU)["cost_usd"])
    ids.append(admin.execute(copy, (0,)).fetchone())
    try:
        assert (before, Decimal(o.trial(HAIKU)["cost_usd"])) == (Decimal("0.000035"), Decimal("0.015"))
    finally:
        added = [row[0] for row in ids if row]
        admin.execute("DELETE FROM model_usage WHERE model_id = ANY(%s)", (added,))
        admin.execute("DELETE FROM models WHERE id = ANY(%s)", (added,))


# ---------------------------------------------------------------- limits


def test_nothing_is_sent_until_everything_is_set_up(office: Callable[[], Office], ai: FakeProviders) -> None:
    o = office()
    assert "not approved" in o.trial(expect=409)["detail"]
    o.approve(SONNET)
    assert "Add a key" in o.trial(expect=409)["detail"]
    o.key()
    assert "monthly spending limit" in o.trial(expect=409)["detail"]
    o.cap("5", "day")
    assert "monthly spending limit" in o.trial(expect=409)["detail"]
    assert ai.requests == []
    o.cap("5")
    assert o.trial()["text"].startswith("This is a test reply")
    o.send("PUT", f"{o.ai}/models", {"models": ["anthropic/claude-made-up"]}, expect=422)
    o.approve()
    assert "not approved" in o.trial(expect=409)["detail"]


def test_a_call_that_might_not_fit_is_not_made(office: Callable[[], Office], ai: FakeProviders) -> None:
    o = office().ready(SONNET, usd="0.02")  # 2,000 output tokens alone could cost $0.02
    detail = o.trial(expect=409)["detail"]
    assert "$0.0200 is left of the organization's monthly limit" in detail
    o.cap("5")
    for period, name in (("day", "daily limit"), ("run", "limit for one run")):
        o.cap("0.01", period, workspace=True)
        assert f"workspace's {name}" in o.trial(expect=409)["detail"]
        o.cap(None, period, workspace=True)
    assert ai.requests == []
    o.trial()
    limits = o.send("GET", f"{o.base}/ai-limits", expect=200)
    assert [(x["period"], Decimal(x["spent_usd"])) for x in limits] == [("month", Decimal("0.0007"))]


def test_calls_at_the_same_moment_cannot_overspend(
    office: Callable[[], Office], ai: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    o = office().ready(SONNET, usd="0.07")  # room for three calls of at most $0.0214
    check = budget._check_limits

    def check_slowly(*args: Any) -> None:
        check(*args)
        time.sleep(0.2)  # long enough for the other calls to look at the same total, if nothing stops them

    monkeypatch.setattr(budget, "_check_limits", check_slowly)
    release = threading.Event()
    refused: list[str] = []

    def slow(_: httpx2.Request) -> httpx2.Response:
        assert release.wait(8)
        return anthropic_reply()

    def call(_: int) -> bool:
        try:
            o.gateway.complete(o.caller, HI, SONNET)
        except CallRefused as e:
            refused.append(str(e))
            if len(refused) == 5:
                release.set()
            return False
        return True

    ai.queue = [slow] * 8
    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(call, range(8))) == 3
    assert len(ai.requests) == 3
    assert Decimal(o.usage()["month_usd"]) == Decimal("0.0021")  # three real costs, no reservations left


def test_task_budget_is_respected(
    office: Callable[[], Office], admin: psycopg.Connection[Any], ai: FakeProviders
) -> None:
    o = office().ready(SONNET)
    columns = {
        r[0]
        for r in admin.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'tasks' "
            "AND is_nullable = 'NO' AND column_default IS NULL"
        ).fetchall()
    }
    values: dict[str, Any] = {
        "org_id": o.org,
        "workspace_id": o.ws,
        "title": "T",
        "objective": "T",
        "budget_usd": "0.03",
        "correlation_id": uuid4(),
        "engine": "software_engineering",
        "idempotency_key": "test",
        "created_by": o.caller.user_id,
    }
    names = sorted(columns | {"budget_usd"})
    marks = ", ".join(["%s"] * len(names))
    task = admin.execute(
        f"INSERT INTO tasks ({', '.join(names)}) VALUES ({marks}) RETURNING id",  # type: ignore[arg-type]  # noqa: S608
        [values[n] for n in names],
    ).fetchone()
    assert task
    caller = Caller(o.caller.org_id, o.caller.workspace_id, o.caller.user_id, "agent", task[0])
    ai.queue = [anthropic_reply(input_tokens=5000, output_tokens=0)]  # $0.01
    assert o.gateway.complete(caller, HI, SONNET).cost_usd == Decimal("0.01")
    with pytest.raises(CallRefused, match="task's budget"):
        o.gateway.complete(caller, HI, SONNET)
    assert o.gateway.complete(o.caller, HI, SONNET)  # work outside the task is not affected


# ---------------------------------------------------------------- records, retries and fallback


def test_every_call_is_recorded(office: Callable[[], Office], ai: FakeProviders) -> None:
    o = office().ready(SONNET, GPT, GEMINI)
    costs = [Decimal(o.trial(m)["cost_usd"]) for m in (SONNET, GPT, GEMINI)]
    assert costs == [Decimal("0.0007"), Decimal("0.0007"), Decimal("0.00105")]
    usage = o.usage()
    assert Decimal(usage["month_usd"]) == sum(costs)
    assert [(c["model"], c["outcome"], c["input_tokens"], c["output_tokens"]) for c in usage["recent"]] == [
        ("Gemini Neon", "ok", 100, 50),
        ("GPT-6.2 Sol", "ok", 100, 50),
        ("Claude Sonnet 5.6", "ok", 100, 50),
    ]
    assert usage["recent"][0]["requested_by"] == str(o.caller.user_id)
    assert o.health() == {"anthropic": "healthy", "google": "healthy", "openai": "healthy"}


def test_retries_wait_longer_and_each_is_recorded(
    office: Callable[[], Office], ai: FakeProviders, gateway: ModelGateway
) -> None:
    o = office().ready(SONNET)
    waits: list[float] = []
    gateway.sleep = waits.append
    ai.queue = [error(503), error(429, retry_after="6")]
    done = o.gateway.complete(o.caller, HI, SONNET)
    assert (done.attempts, done.cost_usd, len(ai.requests)) == (3, Decimal("0.0007"), 3)
    assert 1 <= waits[0] <= 1.5 and 6 <= waits[1] <= 6.5
    recent = o.usage()["recent"]
    assert [(c["attempt"], c["outcome"]) for c in recent] == [(3, "ok"), (2, "rate_limited"), (1, "error")]
    waits.clear()
    ai.queue = [error(429, retry_after="3600")]
    with pytest.raises(CallFailed):
        o.gateway.complete(o.caller, HI, SONNET)
    assert waits == [], "waiting an hour would block the caller"


def test_lost_answers_count_at_their_highest_cost(office: Callable[[], Office], ai: FakeProviders) -> None:
    o = office().ready(SONNET)
    ai.queue = [httpx2.ReadTimeout("slow")]
    done = o.gateway.complete(o.caller, HI, SONNET)
    lost = o.usage()["recent"][1]
    assert (lost["outcome"], lost["cost_is_estimate"]) == ("timeout", True)
    assert Decimal(lost["cost_usd"]) > Decimal("0.02")
    assert done.cost_usd == Decimal(lost["cost_usd"]) + Decimal("0.0007")


def test_calls_cut_short_by_a_crash_are_counted(
    office: Callable[[], Office], admin: psycopg.Connection[Any], ai: FakeProviders
) -> None:
    o = office().ready(SONNET)
    admin.execute(
        "INSERT INTO model_reservations (org_id, workspace_id, model_id, requested_by, purpose, call_id, attempt, "
        "amount_usd, expires_at) SELECT %s, %s, id, %s, 'agent', %s, 1, 0.5, now() - interval '1 minute' "
        "FROM models WHERE model_name = 'claude-sonnet-5-6'",
        (o.org, o.ws, o.caller.user_id, uuid4()),
    )
    assert Decimal(o.usage()["month_usd"]) == Decimal("0.5")
    o.trial()
    usage = o.usage()
    assert Decimal(usage["month_usd"]) == Decimal("0.5007")
    assert sorted(c["outcome"] for c in usage["recent"]) == ["ok", "unknown"]


def test_fallback_uses_only_approved_models(office: Callable[[], Office], ai: FakeProviders) -> None:
    o = office().ready(SONNET, GPT)
    ai.queue = [error(503)] * 3
    done = o.gateway.complete(o.caller, HI, SONNET, GPT)
    assert (done.model.ref, done.attempts) == (GPT, 4)
    last = o.usage()["recent"][0]
    assert (last["model"], last["fallback_from"]) == ("GPT-6.2 Sol", "Claude Sonnet 5.6")
    o.approve(SONNET)
    ai.queue = [error(503)] * 3
    ai.requests.clear()
    with pytest.raises(CallRefused, match="not approved"):
        o.gateway.complete(o.caller, HI, SONNET, GPT)
    assert {r.url.host for r in ai.requests} == {"api.anthropic.com"}


def test_some_failures_are_final(office: Callable[[], Office], ai: FakeProviders) -> None:
    o = office().ready(SONNET, GPT)
    ai.queue = [error(400)]
    with pytest.raises(CallFailed, match="rejected"):
        o.gateway.complete(o.caller, HI, SONNET, GPT)
    refusal = anthropic_reply("", stop="refusal", category="cyber", output_tokens=0)
    ai.queue = [refusal]
    done = o.gateway.complete(o.caller, HI, SONNET, GPT)
    assert (done.refused, done.cost_usd) == (True, Decimal(0))
    assert {r.url.host for r in ai.requests} == {"api.anthropic.com"}, "a refusal must not go elsewhere"
    o.key("anthropic", BAD_KEYS["anthropic"])
    assert "did not accept this key" in o.trial(expect=502)["detail"]
    assert o.health()["anthropic"] == "failing"
    assert len(ai.requests) == 3


def test_an_unreadable_answer_is_not_lost(office: Callable[[], Office], ai: FakeProviders) -> None:
    o = office().ready(SONNET)
    ai.queue = [httpx2.Response(200, json={"unexpected": True})]
    with pytest.raises(Exception) as caught:
        o.gateway.complete(o.caller, HI, SONNET)
    assert not isinstance(caught.value, (CallRefused, CallFailed))
    recent = o.usage()["recent"]
    assert [(c["outcome"], c["cost_is_estimate"]) for c in recent] == [("error", True)]


def test_waiting_for_a_provider_holds_no_database_connection(
    office: Callable[[], Office], ai: FakeProviders, shared_app: FastAPI
) -> None:
    o = office().ready(SONNET)
    in_use: list[int] = []

    def look(_: httpx2.Request) -> httpx2.Response:
        in_use.append(shared_app.state.db._app.pool.checkedout())
        return anthropic_reply()

    ai.queue = [look]
    o.trial()
    assert in_use == [0]


def test_highest_cost_is_never_below_the_real_cost(
    gateway: ModelGateway, office: Callable[[], Office]
) -> None:
    o = office()
    with gateway.db.tenant(user_id=o.caller.user_id, org_id=o.caller.org_id) as conn:
        models: list[Model] = list(budget.current_models(conn).values())
    for words in ("Hi", "\N{GRINNING FACE}" * 5_000, "a b " * 60_000):
        request = ModelRequest((Message("user", words),), max_output_tokens=100)
        worst = Usage(len(words.encode()), 100)  # one token for every byte
        for model in models:
            written = Usage(worst.input_tokens, 100, cache_write_tokens=worst.input_tokens)
            assert model.highest_cost(request) >= max(model.cost(worst), model.cost(written))


def test_time_is_measured(office: Callable[[], Office], ai: FakeProviders) -> None:
    def slow(_: httpx2.Request) -> httpx2.Response:
        time.sleep(0.2)
        return anthropic_reply()

    o = office().ready(SONNET)
    ai.queue = [slow]
    assert 200 <= o.trial()["latency_ms"] < 5000
