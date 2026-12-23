"""Tests run against a real, throwaway PostgreSQL database that is created and dropped here."""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from argon2 import PasswordHasher
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import sql
from pydantic import SecretStr
from sqlalchemy import make_url

from abp.core import security
from abp.core.config import Settings, get_settings
from abp.identity import accounts
from abp.main import create_app
from abp.model_gateway.providers import default_providers
from tests.fake_providers import FakeProviders

PASSWORD = "correct horse battery"


@pytest.fixture(scope="session", autouse=True)
def quick_password_hashing() -> Iterator[None]:
    """The real settings are slow on purpose. test_accounts checks that production still uses them."""
    quick = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(security, "hasher", quick)
        patch.setattr(accounts, "hasher", quick)
        yield


@pytest.fixture(scope="session")
def settings() -> Iterator[Settings]:
    base = get_settings()
    name = f"abp_test_{uuid4().hex[:8]}"
    fields = ("migration_database_url", "app_database_url", "auth_database_url")
    urls = {f: make_url(getattr(base, f).get_secret_value()) for f in fields}
    owner = urls["migration_database_url"].set(drivername="postgresql")
    admin = owner.set(database="postgres").render_as_string(hide_password=False)
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        test_urls = {
            f: SecretStr(u.set(database=name).render_as_string(hide_password=False)) for f, u in urls.items()
        }
        config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
        config.attributes["url"] = test_urls["migration_database_url"].get_secret_value()
        command.upgrade(config, "head")
        yield base.model_copy(update=test_urls)
    finally:
        with psycopg.connect(admin, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def admin(settings: Settings) -> Iterator[psycopg.Connection[Any]]:
    """A superuser connection, for arranging and inspecting data. It bypasses row-level security."""
    url = make_url(settings.migration_database_url.get_secret_value()).set(drivername="postgresql")
    with psycopg.connect(url.render_as_string(hide_password=False), autocommit=True) as conn:
        yield conn


@dataclass
class Outbox:
    messages: list[tuple[str, str, str]] = field(default_factory=list)

    def send(self, to: str, subject: str, body: str) -> None:
        self.messages.append((to, subject, body))

    def token(self, to: str) -> str:
        body = next(b for t, _, b in reversed(self.messages) if t == to)
        found = re.search(r"#token=(\S+)", body)
        assert found, body
        return found[1]


FAKE = FakeProviders()


@pytest.fixture
def ai() -> Iterator[FakeProviders]:
    FAKE.reset()
    yield FAKE
    FAKE.reset()


@pytest.fixture(scope="session")
def shared_app(settings: Settings) -> Iterator[FastAPI]:
    app = create_app(settings, default_providers(FAKE.transport))
    yield app
    app.state.db.dispose()


@pytest.fixture
def outbox(shared_app: FastAPI, admin: psycopg.Connection[Any]) -> Outbox:
    admin.execute("TRUNCATE rate_limits")
    shared_app.state.mailer = Outbox()
    return shared_app.state.mailer


@dataclass
class Person:
    client: TestClient
    email: str

    def new_org(self, name: str = "Acme") -> str:
        response = self.client.post("/organizations", json={"name": name})
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def member_id(self, org: str, email: str) -> str:
        return next(
            m["id"] for m in self.client.get(f"/organizations/{org}/members").json() if m["email"] == email
        )


class People:
    def __init__(self, app: FastAPI, outbox: Outbox) -> None:
        self.app, self.outbox = app, outbox

    def client(self) -> TestClient:
        return TestClient(self.app, client=("127.0.0.1", 50000))

    def join(self, name: str = "user") -> Person:
        email = f"{name}-{uuid4().hex[:8]}@example.com"
        client = self.client()
        assert client.post("/auth/register", json={"email": email}).status_code == 202
        body = {"token": self.outbox.token(email), "password": PASSWORD, "display_name": name}
        assert client.post("/auth/set-password", json=body).status_code == 204
        assert client.post("/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200
        return Person(client, email)

    def add(self, owner: Person, org: str, role: str) -> Person:
        person = self.join(role)
        response = owner.client.post(
            f"/organizations/{org}/invitations", json={"email": person.email, "role": role}
        )
        assert response.status_code == 201, response.text
        accepted = person.client.post("/invitations/accept", json={"token": self.outbox.token(person.email)})
        assert accepted.status_code == 200, accepted.text
        return person


@pytest.fixture
def people(shared_app: FastAPI, outbox: Outbox) -> People:
    return People(shared_app, outbox)
