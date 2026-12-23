from concurrent.futures import ThreadPoolExecutor
from typing import Any

import psycopg
import pytest

from tests.conftest import Outbox, People


def test_new_organization_has_an_owner_and_a_workspace(people: People) -> None:
    ada = people.join("Ada")
    org = ada.new_org("Acme & Sons")
    assert [(o["id"], o["role"]) for o in ada.client.get("/organizations").json()] == [(org, "owner")]
    assert [w["name"] for w in ada.client.get(f"/organizations/{org}/workspaces").json()] == ["Main"]


def test_workspace_rules(people: People) -> None:
    ada = people.join()
    url = f"/organizations/{ada.new_org()}/workspaces"
    main = ada.client.get(url).json()[0]["id"]
    assert ada.client.delete(f"{url}/{main}").status_code == 409  # the last one stays
    second = ada.client.post(url, json={"name": "Data"}).json()["id"]
    assert ada.client.post(url, json={"name": "data"}).status_code == 409
    assert ada.client.patch(f"{url}/{second}", json={"name": "Main"}).status_code == 409
    assert ada.client.delete(f"{url}/{second}").status_code == 204
    assert ada.client.post(url, json={"name": "Data"}).status_code == 201  # the name is free again
    assert ada.client.post(url, json={"name": "   "}).status_code == 422


def test_invited_person_joins_with_the_right_role(people: People) -> None:
    ada = people.join()
    org = ada.new_org()
    dev = people.add(ada, org, "developer")
    detail = dev.client.get(f"/organizations/{org}").json()
    assert detail["role"] == "developer"
    assert "agents.edit" in detail["permissions"] and "members.manage" not in detail["permissions"]
    assert {m["email"] for m in dev.client.get(f"/organizations/{org}/members").json()} == {
        ada.email,
        dev.email,
    }
    assert ada.client.get(f"/organizations/{org}/invitations").json() == []


def test_invitations_cannot_be_misused(
    people: People, outbox: Outbox, admin: psycopg.Connection[Any]
) -> None:
    ada, bob, eve = people.join(), people.join("bob"), people.join("eve")
    org = ada.new_org()
    url = f"/organizations/{org}/invitations"

    def invite() -> tuple[str, str]:
        made = ada.client.post(url, json={"email": bob.email, "role": "viewer"})
        assert made.status_code == 201
        return made.json()["id"], outbox.token(bob.email)

    def accept(who: Any, token: str) -> int:
        return who.client.post("/invitations/accept", json={"token": token}).status_code

    _, first = invite()
    assert accept(eve, first) == 400  # sent to somebody else
    second_id, second = invite()
    assert accept(bob, first) == 400  # replaced by the second
    assert ada.client.delete(f"{url}/{second_id}").status_code == 204
    assert accept(bob, second) == 400  # revoked
    _, third = invite()
    admin.execute("UPDATE invitations SET expires_at = now() WHERE org_id = %s", [org])
    assert accept(bob, third) == 400  # expired
    _, fourth = invite()
    assert accept(bob, fourth) == 200
    assert accept(bob, fourth) == 400  # works once
    assert accept(bob, "nonsense") == 400
    assert ada.client.post(url, json={"email": bob.email, "role": "viewer"}).status_code == 409


def test_only_owners_control_ownership(people: People) -> None:
    ada = people.join()
    org = ada.new_org()
    boss = people.add(ada, org, "admin")
    members = f"/organizations/{org}/members"
    ada_id, boss_id = ada.member_id(org, ada.email), ada.member_id(org, boss.email)
    assert boss.client.patch(f"{members}/{boss_id}", json={"role": "owner"}).status_code == 403
    assert boss.client.patch(f"{members}/{ada_id}", json={"role": "viewer"}).status_code == 403
    assert boss.client.delete(f"{members}/{ada_id}").status_code == 403
    invite = {"email": "x@example.com", "role": "owner"}
    assert boss.client.post(f"/organizations/{org}/invitations", json=invite).status_code == 403
    assert ada.client.post(f"/organizations/{org}/leave").status_code == 409  # the last owner stays
    assert ada.client.patch(f"{members}/{ada_id}", json={"role": "viewer"}).status_code == 409
    assert ada.client.patch(f"{members}/{boss_id}", json={"role": "owner"}).status_code == 204
    assert ada.client.post(f"/organizations/{org}/leave").status_code == 204
    assert ada.client.get(f"/organizations/{org}").status_code == 404


def test_two_owners_cannot_remove_each_other_at_once(people: People) -> None:
    for _ in range(5):
        ada = people.join()
        org = ada.new_org()
        bob = people.add(ada, org, "owner")
        ids = {p.email: ada.member_id(org, p.email) for p in (ada, bob)}
        with ThreadPoolExecutor(2) as pool:
            jobs = [
                pool.submit(who.client.delete, f"/organizations/{org}/members/{ids[other.email]}")
                for who, other in ((ada, bob), (bob, ada))
            ]
            codes = [j.result().status_code for j in jobs]
        # The slower one finds either that it is the last owner, or that it is no longer a member.
        assert codes.count(204) == 1 and set(codes) <= {204, 404, 409}
        left = [p for p in (ada, bob) if p.client.get(f"/organizations/{org}").status_code == 200]
        assert len(left) == 1


@pytest.mark.parametrize(
    ("role", "rename", "invite", "audit"),
    [
        ("admin", 200, 201, 200),
        ("manager", 403, 403, 403),
        ("developer", 403, 403, 403),
        ("analyst", 403, 403, 403),
        ("viewer", 403, 403, 403),
    ],
)
def test_roles(people: People, role: str, rename: int, invite: int, audit: int) -> None:
    ada = people.join()
    org = ada.new_org()
    client = people.add(ada, org, role).client
    assert client.get(f"/organizations/{org}").status_code == 200
    assert client.patch(f"/organizations/{org}", json={"name": "N"}).status_code == rename
    body = {"email": "new@example.com", "role": "viewer"}
    assert client.post(f"/organizations/{org}/invitations", json=body).status_code == invite
    assert client.get(f"/organizations/{org}/audit-log").status_code == audit


def test_every_change_is_audited(people: People) -> None:
    ada = people.join()
    org = ada.new_org()
    base = f"/organizations/{org}"
    ada.client.patch(base, json={"name": "New name"})
    ws = ada.client.post(f"{base}/workspaces", json={"name": "Data"}).json()["id"]
    ada.client.patch(f"{base}/workspaces/{ws}", json={"name": "Data 2"})
    ada.client.delete(f"{base}/workspaces/{ws}")
    bob = people.add(ada, org, "viewer")
    member = ada.member_id(org, bob.email)
    ada.client.patch(f"{base}/members/{member}", json={"role": "analyst"})
    ada.client.delete(f"{base}/members/{member}")
    pending = ada.client.post(
        f"{base}/invitations", json={"email": "z@example.com", "role": "viewer"}
    ).json()["id"]
    ada.client.delete(f"{base}/invitations/{pending}")
    people.add(ada, org, "viewer").client.post(f"{base}/leave")
    log = ada.client.get(f"{base}/audit-log").json()
    assert [e["action"] for e in reversed(log)] == [
        "organization.created",
        "organization.renamed",
        "workspace.created",
        "workspace.renamed",
        "workspace.deleted",
        "invitation.created",
        "invitation.accepted",
        "member.role_changed",
        "member.removed",
        "invitation.created",
        "invitation.revoked",
        "invitation.created",
        "invitation.accepted",
        "member.left",
    ]
    assert next(e for e in log if e["action"] == "member.role_changed")["details"]["old"] == "viewer"
    page = ada.client.get(f"{base}/audit-log", params={"before": log[2]["id"], "size": 2}).json()
    assert [e["id"] for e in page] == [log[3]["id"], log[4]["id"]]


def test_a_refused_change_leaves_no_trace(people: People) -> None:
    ada = people.join()
    base = f"/organizations/{ada.new_org()}"
    assert ada.client.post(f"{base}/workspaces", json={"name": "Main"}).status_code == 409
    assert len(ada.client.get(f"{base}/audit-log").json()) == 1
