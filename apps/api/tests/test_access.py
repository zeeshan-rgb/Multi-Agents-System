"""Checks that apply to every endpoint, including ones added later."""

import re
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated, Any
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from abp.core.config import Settings
from abp.core.db import Database
from abp.main import create_app
from abp.permissions import Tenant, list_endpoints, tenant_with
from tests.conftest import People
from tests.fake_providers import GOOD_KEYS

PUBLIC = {"/health", "/auth/register", "/auth/password-reset", "/auth/set-password", "/auth/login"}

# A valid body for each organization endpoint that needs one. A new endpoint must be added here.
WORKSPACE = "/organizations/{org_id}/workspaces/{workspace_id}"
BODIES: dict[tuple[str, str], dict[str, Any]] = {
    ("PATCH", "/organizations/{org_id}"): {"name": "Changed"},
    ("POST", "/organizations/{org_id}/workspaces"): {"name": "Changed"},
    ("PATCH", "/organizations/{org_id}/workspaces/{workspace_id}"): {"name": "Changed 2"},
    ("PATCH", "/organizations/{org_id}/members/{member_id}"): {"role": "analyst"},
    ("POST", "/organizations/{org_id}/invitations"): {"email": "new@example.com", "role": "viewer"},
    ("PUT", WORKSPACE + "/ai/keys/{provider}"): {"key": GOOD_KEYS["anthropic"]},
    ("PUT", WORKSPACE + "/ai/models"): {"models": ["anthropic/claude-haiku-5-5"]},
    ("POST", WORKSPACE + "/ai/try"): {"model": "anthropic/claude-haiku-5-5", "prompt": "Hi"},
    ("PUT", "/organizations/{org_id}/ai-limits"): {"period": "month", "limit_usd": "5"},
}


def test_every_endpoint_declares_who_may_call_it(shared_app: FastAPI) -> None:
    found = list_endpoints(shared_app)
    # Compared with the published API description, so an endpoint this listing misses is noticed.
    described = {(m.upper(), path) for path, item in shared_app.openapi()["paths"].items() for m in item}
    assert {(e.method, e.path) for e in found} == described
    assert {e.path for e in found if e.access == "public"} == PUBLIC
    for endpoint in found:
        if "{org_id}" in endpoint.path:
            assert "." in endpoint.access, f"{endpoint.path} needs a named permission"


def test_app_refuses_to_start_with_an_undeclared_endpoint(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from abp.identity import accounts

    monkeypatch.setattr(accounts.router, "routes", list(accounts.router.routes))
    accounts.router.add_api_route("/oops", lambda: None)
    with pytest.raises(RuntimeError, match="/oops"):
        create_app(settings)


def test_signed_out_callers_are_refused(shared_app: FastAPI, people: People) -> None:
    client = people.client()
    for endpoint in list_endpoints(shared_app):
        if endpoint.path not in PUBLIC:
            path = re.sub(r"{\w+}", str(uuid4()), endpoint.path)
            body = BODIES.get((endpoint.method, endpoint.path), {"name": "x", "token": "x"})
            sent = None if endpoint.method in ("GET", "DELETE") else body
            assert client.request(endpoint.method, path, json=sent).status_code == 401, endpoint


def test_one_organization_cannot_reach_another(shared_app: FastAPI, people: People) -> None:
    ada, eve = people.join("ada"), people.join("eve")
    org_a, org_e = ada.new_org("A"), eve.new_org("E")
    bob = people.add(ada, org_a, "viewer")
    base = f"/organizations/{org_a}"
    ids = {
        "workspace_id": ada.client.post(f"{base}/workspaces", json={"name": "Second"}).json()["id"],
        "member_id": ada.member_id(org_a, bob.email),
        "invitation_id": ada.client.post(
            f"{base}/invitations", json={"email": "p@example.com", "role": "viewer"}
        ).json()["id"],
        "provider": "anthropic",
    }
    scoped = [(e.method, e.path) for e in list_endpoints(shared_app) if "{org_id}" in e.path]
    assert len(scoped) >= 14

    def call(client: TestClient, method: str, path: str, org: str) -> Any:
        url = path.replace("{org_id}", org)
        for name, value in ids.items():
            url = url.replace(f"{{{name}}}", value)
        return client.request(method, url, json=BODIES.get((method, path)))

    def snapshot() -> list[Any]:
        return [
            ada.client.get(f"{base}{p}").json()
            for p in ("", "/workspaces", "/members", "/invitations", "/audit-log", "/ai-limits")
        ]

    before = snapshot()
    for method, path in scoped:
        response = call(eve.client, method, path, org_a)
        assert (response.status_code, response.json()) == (404, {"detail": "Not found."}), (method, path)
        if "_id}" in path.replace(
            "{org_id}", ""
        ):  # her own organization, but Ada's workspace, member or invitation
            assert call(eve.client, method, path, org_e).status_code == 404, (method, path)
    assert snapshot() == before

    # The same calls work for Ada, so the refusals above were not caused by a malformed request.
    order = {"GET": 0, "PATCH": 1, "PUT": 1, "POST": 2, "DELETE": 3}
    for method, path in sorted(scoped, key=lambda s: (order[s[0]], -len(s[1]))):
        client = bob.client if path.endswith("/leave") else ada.client
        if (method, path) == ("DELETE", "/organizations/{org_id}/members/{member_id}"):
            ids["member_id"] = ada.member_id(org_a, people.add(ada, org_a, "viewer").email)
        assert call(client, method, path, org_a).status_code < 300, (method, path)


def test_pooled_connections_do_not_keep_tenant_context(settings: Settings, people: People) -> None:
    ada, eve = people.join(), people.join()
    orgs = [UUID(ada.new_org()), UUID(eve.new_org())]
    users = [UUID(p.client.get("/me").json()["id"]) for p in (ada, eve)]
    db = Database(settings)
    db._app = create_engine(settings.app_database_url.get_secret_value(), pool_size=1, max_overflow=0)
    try:
        for i in (0, 1, 0):
            with db.tenant(user_id=users[i], org_id=orgs[i]) as conn:
                assert conn.execute(text("SELECT DISTINCT org_id FROM workspaces")).scalars().all() == [
                    orgs[i]
                ]
            with db._app.begin() as bare:  # the same physical connection, with no context set
                assert bare.execute(text("SELECT count(*) FROM workspaces")).scalar_one() == 0
        with pytest.raises(ZeroDivisionError), db.tenant(user_id=users[0], org_id=orgs[0]):
            raise ZeroDivisionError
        with db._app.begin() as bare:
            assert bare.execute(text("SELECT count(*) FROM workspaces")).scalar_one() == 0
    finally:
        db.dispose()


def test_mixed_parallel_requests_stay_separate(people: People) -> None:
    pairs = [(p, p.new_org(f"Org {i}")) for i, p in enumerate([people.join() for _ in range(3)])]

    def check(n: int) -> bool:
        person, org = pairs[n % 3]
        return [o["id"] for o in person.client.get("/organizations").json()] == [org]

    with ThreadPoolExecutor(3) as pool:
        assert all(pool.map(check, range(60)))


def test_a_failed_commit_is_not_reported_as_success(settings: Settings, people: People) -> None:
    ada = people.join()
    org = ada.new_org()
    app = create_app(settings)

    @app.get("/organizations/{org_id}/fails-on-commit")
    def fails(tenant: Annotated[Tenant, tenant_with("org.view")]) -> str:
        tenant.conn.execute(
            text("CREATE TEMP TABLE t (id int UNIQUE DEFERRABLE INITIALLY DEFERRED) ON COMMIT DROP")
        )
        tenant.conn.execute(text("INSERT INTO t VALUES (1), (1)"))
        return "saved"

    client = TestClient(app, raise_server_exceptions=False, cookies=dict(ada.client.cookies))
    assert client.get(f"/organizations/{org}/fails-on-commit").status_code == 500
    app.state.db.dispose()
