import re

import pytest
from starlette.testclient import TestClient

from docintel.db.types import Role
from docintel.services import accounts
from tests.api.conftest import ORIGIN, PASSWORD

pytestmark = pytest.mark.services

UNKNOWN = "01890000-0000-7000-8000-000000000000"


def test_signing_in_and_out(api):
    client = api.signed_in(Role.ADMIN)
    me = client.get("/v1/auth/me")
    assert me.json() == {"name": "Admin", "email": "admin@example.com", "role": "admin"}
    assert client.post("/v1/auth/logout").status_code == 204
    assert client.get("/v1/auth/me").status_code == 401


def test_the_session_cookie_is_out_of_reach_for_scripts_and_other_sites(api):
    accounts.create_user(api.bench.runtime.database, "a@b.example", "A", PASSWORD, Role.VIEWER)
    answer = api.client(Origin=ORIGIN).post(
        "/v1/auth/login", json={"email": "a@b.example", "password": PASSWORD}
    )
    cookie = answer.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "path=/" in cookie


def test_a_wrong_password_says_nothing_about_the_account(api):
    api.signed_in(Role.VIEWER)
    client = api.client(Origin=ORIGIN)
    known = client.post("/v1/auth/login", json={"email": "viewer@example.com", "password": "x"})
    unknown = client.post("/v1/auth/login", json={"email": "who@example.com", "password": "x"})
    assert known.status_code == unknown.status_code == 401
    assert known.json()["detail"] == unknown.json()["detail"]
    assert known.json()["code"] == "invalid_credentials"
    assert known.headers["content-type"] == "application/problem+json"


def test_guessing_passwords_is_slowed_down(api):
    client = api.client(Origin=ORIGIN)
    guess = {"email": "ana@example.com", "password": "guess"}
    answers = [client.post("/v1/auth/login", json=guess) for _ in range(11)]
    assert [answer.status_code for answer in answers] == [401] * 10 + [429]
    assert 0 < int(answers[-1].headers["retry-after"]) <= 60
    other = client.post("/v1/auth/login", json={**guess, "email": "ben@example.com"})
    assert other.status_code == 401


def test_a_client_that_sends_too_much_is_asked_to_wait(make_api):
    client = make_api(requests_per_minute=5).signed_in()
    codes = [client.get("/v1/auth/me").status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]


def _operations(api):
    for path, operations in api.app.openapi()["paths"].items():
        for method in operations:
            yield method, re.sub(r"\{(\w+)\}", lambda m: "1" if "number" in m[1] else UNKNOWN, path)


def test_nothing_is_open_to_strangers(api):
    client = api.client(Origin=ORIGIN)
    seen = 0
    for method, path in _operations(api):
        if path in ("/v1/auth/login", "/healthz", "/readyz"):
            continue
        answer = client.request(method, path)
        assert answer.status_code == 401, f"{method} {path}"
        seen += 1
    assert seen > 20


def test_viewers_can_look_but_not_touch(api):
    client = api.signed_in(Role.VIEWER)
    for method, path in _operations(api):
        if method == "get" or "/auth/" in path or path in ("/healthz", "/readyz"):
            continue
        answer = client.request(method, path)
        assert answer.status_code == 403, f"{method} {path}"
        assert answer.json()["code"] == "not_allowed"
    assert client.get("/v1/documents").status_code == 200


def test_only_admins_delete_documents(api):
    assert api.signed_in(Role.REVIEWER).delete(f"/v1/documents/{UNKNOWN}").status_code == 403
    assert api.signed_in(Role.ADMIN).delete(f"/v1/documents/{UNKNOWN}").status_code == 404


@pytest.mark.parametrize("origin", ["https://evil.example", "null", None])
def test_other_sites_cannot_use_the_cookie(api, origin):
    client = api.signed_in(Role.ADMIN)
    del client.headers["origin"]
    headers = {"Origin": origin} if origin else {}
    answer = client.delete(f"/v1/documents/{UNKNOWN}", headers=headers)
    assert (answer.status_code, answer.json()["code"]) == (403, "wrong_origin")


def test_other_systems_use_a_key(api):
    database = api.bench.runtime.database
    key = accounts.create_key(database, "ERP import", Role.REVIEWER)
    client = api.client(Authorization=f"Bearer {key}")
    assert client.get("/v1/auth/me").json() == {
        "name": "ERP import",
        "email": None,
        "role": "reviewer",
    }
    assert client.post(f"/v1/documents/{UNKNOWN}/reprocess", json={}).status_code == 404
    wrong = api.client(Authorization="Bearer dk_wrong").get("/v1/auth/me")
    assert wrong.status_code == 401
    assert wrong.headers["www-authenticate"] == "Bearer"


def test_signing_out_also_empties_the_cache(api):
    """Pictures of pages stay in the browser for a while."""
    answer = api.signed_in(Role.VIEWER).post("/v1/auth/logout")
    assert answer.headers["clear-site-data"] == '"cache"'


def test_in_production_the_cookie_only_travels_encrypted(make_api):
    api = make_api(environment="production")
    accounts.create_user(api.bench.runtime.database, "a@b.example", "A", PASSWORD, Role.VIEWER)
    client = TestClient(api.app, base_url="https://localhost:3000", headers={"Origin": ORIGIN})
    answer = client.post("/v1/auth/login", json={"email": "a@b.example", "password": PASSWORD})
    cookie = answer.headers["set-cookie"]
    assert cookie.startswith("__Host-docintel_session=")
    assert "Secure" in cookie
    assert client.get("/v1/auth/me").status_code == 200
    assert client.post("/v1/auth/logout").status_code == 204
    assert client.get("/v1/auth/me").status_code == 401
