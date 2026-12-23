import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import uuid4

import psycopg
import pytest

from abp.core.config import Settings
from tests.conftest import PASSWORD, Outbox, People

NEW = "another long password"


def login(client: Any, email: str, password: str) -> int:
    return client.post("/auth/login", json={"email": email, "password": password}).status_code


def test_register_sign_in_and_sign_out(people: People) -> None:
    person = people.join("Ada")
    assert person.client.get("/me").json()["display_name"] == "Ada"
    cookie = person.client.cookies["abp_session"]
    assert person.client.post("/auth/logout").status_code == 204
    assert person.client.get("/me").status_code == 401
    # The old cookie is dead on the server too, not just forgotten by the browser.
    replay = people.client()
    replay.cookies.set("abp_session", cookie)
    assert replay.get("/me").status_code == 401


def test_session_cookie_flags(people: People) -> None:
    person = people.join()
    header = person.client.post("/auth/login", json={"email": person.email, "password": PASSWORD}).headers[
        "set-cookie"
    ]
    assert "HttpOnly" in header and "SameSite=lax" in header


@pytest.mark.parametrize("change", ["expires_at = now()", "revoked_at = now()"])
def test_expired_and_revoked_sessions_stop_working(
    people: People, admin: psycopg.Connection[Any], change: str
) -> None:
    person = people.join()
    query = f"UPDATE sessions SET {change} WHERE user_id = (SELECT id FROM users WHERE email = %s)"  # noqa: S608
    admin.execute(query.encode(), [person.email])
    assert person.client.get("/me").status_code == 401


def test_disabled_account_is_locked_out(people: People, admin: psycopg.Connection[Any]) -> None:
    person = people.join()
    admin.execute("UPDATE users SET disabled_at = now() WHERE email = %s", [person.email])
    assert person.client.get("/me").status_code == 401
    assert login(people.client(), person.email, PASSWORD) == 401


def test_password_reset_replaces_password_and_ends_sessions(people: People, outbox: Outbox) -> None:
    person = people.join()
    client = people.client()
    assert client.post("/auth/password-reset", json={"email": person.email}).status_code == 202
    body = {"token": outbox.token(person.email), "password": NEW}
    assert client.post("/auth/set-password", json=body).status_code == 204
    assert person.client.get("/me").status_code == 401
    assert login(client, person.email, PASSWORD) == 401
    assert login(client, person.email, NEW) == 200
    assert client.post("/auth/set-password", json=body).status_code == 400  # a link works once


def test_a_link_expires_and_survives_a_rejected_password(
    people: People, outbox: Outbox, admin: psycopg.Connection[Any]
) -> None:
    client, email = people.client(), f"{uuid4().hex}@example.com"
    client.post("/auth/register", json={"email": email})
    body = {"token": outbox.token(email), "password": PASSWORD}
    assert client.post("/auth/set-password", json={**body, "password": "short"}).status_code == 422
    assert (
        client.post("/auth/set-password", json=body).status_code == 422
    )  # name missing; must not use up the link
    admin.execute("UPDATE account_tokens SET expires_at = now() WHERE used_at IS NULL")
    assert client.post("/auth/set-password", json={**body, "display_name": "A"}).status_code == 400


def test_links_say_whether_a_name_is_still_needed(people: People, outbox: Outbox) -> None:
    client, email = people.client(), f"{uuid4().hex}@example.com"
    client.post("/auth/register", json={"email": email})
    client.post("/auth/password-reset", json={"email": email})  # reset before the account was ever finished
    assert ["set-password?new=1#" in m[2] for m in outbox.messages] == [True, True]
    person = people.join()
    client.post("/auth/password-reset", json={"email": person.email})
    assert "set-password#" in outbox.messages[-1][2]


def test_one_link_used_twice_at_once_works_once(people: People, outbox: Outbox) -> None:
    client, email = people.client(), f"{uuid4().hex}@example.com"
    client.post("/auth/register", json={"email": email})
    body = {"token": outbox.token(email), "password": PASSWORD, "display_name": "A"}
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(
            pool.map(lambda _: people.client().post("/auth/set-password", json=body).status_code, range(2))
        )
    assert codes == [204, 400]


def test_responses_do_not_reveal_who_has_an_account(people: People, outbox: Outbox) -> None:
    person, client = people.join(), people.client()
    unknown = f"{uuid4().hex}@example.com"
    for path in ("/auth/register", "/auth/password-reset"):
        a, b = (client.post(path, json={"email": e}) for e in (person.email, f"x{unknown}"))
        assert (a.status_code, a.content) == (b.status_code, b.content)
    a, b = (
        client.post("/auth/login", json={"email": e, "password": "wrong"}) for e in (person.email, unknown)
    )
    assert (a.status_code, a.content) == (b.status_code, b.content) == (401, a.content)
    registered = [m for m in outbox.messages if m[0] == person.email and "already" in m[1]]
    assert registered and "token" not in registered[0][2]


def test_guessing_is_limited(people: People) -> None:
    person, client = people.join(), people.client()
    codes = [login(client, person.email, "wrong password") for _ in range(11)]
    assert codes[0] == 401 and codes[-1] == 429
    assert login(client, person.email, PASSWORD) == 429


def test_writes_from_another_site_are_blocked(people: People) -> None:
    person = people.join()
    evil = person.client.post(
        "/organizations", json={"name": "X"}, headers={"Origin": "https://evil.example"}
    )
    assert evil.status_code == 403
    ours = person.client.post(
        "/organizations", json={"name": "X"}, headers={"Origin": "http://localhost:3410"}
    )
    assert ours.status_code == 201


def test_rejected_input_is_not_echoed(people: People) -> None:
    response = people.client().post(
        "/auth/login", json={"email": "not-an-email", "password": "hunter2secret"}
    )
    assert response.status_code == 422 and "hunter2secret" not in response.text


def test_production_uses_secure_cookies_and_https(settings: Settings) -> None:
    values = settings.model_dump()
    production = Settings(**{**values, "environment": "production", "web_origin": "https://app.example.com"})
    assert production.secure_cookies
    with pytest.raises(ValueError, match="https"):
        Settings(**{**values, "environment": "production"})


def test_production_password_hashing_is_slow_on_purpose() -> None:
    """Runs in a new process, where the quick test hasher is not installed."""
    code = "from abp.identity.accounts import hasher as h; print(h.type.name, h.time_cost, h.memory_cost)"
    kind, passes, kibibytes = subprocess.check_output([sys.executable, "-c", code], text=True).split()
    assert kind == "ID" and int(passes) >= 2 and int(kibibytes) >= 19456  # OWASP minimum for Argon2id
