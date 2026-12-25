from collections.abc import Callable, Iterator
from dataclasses import dataclass

import pytest
from argon2 import PasswordHasher
from fastapi import FastAPI
from starlette.testclient import TestClient

from docintel import security
from docintel.api.app import create_app
from docintel.db.types import Role
from docintel.services import accounts
from tests.support.bench import *  # noqa: F403
from tests.support.bench import Bench
from tests.support.services import *  # noqa: F403

ORIGIN = "http://localhost:3000"
PASSWORD = "correct horse battery"


@dataclass
class Api:
    app: FastAPI
    bench: Bench

    def client(self, **headers) -> TestClient:
        return TestClient(self.app, base_url=ORIGIN, headers=headers)

    def signed_in(self, role: Role = Role.REVIEWER) -> TestClient:
        """A browser in which someone with this role has signed in."""
        email = f"{role}@example.com"
        accounts.create_user(self.bench.runtime.database, email, role.title(), PASSWORD, role)
        client = self.client(Origin=ORIGIN)
        answer = client.post("/v1/auth/login", json={"email": email, "password": PASSWORD})
        assert answer.status_code == 200, answer.text
        return client


@pytest.fixture(scope="session", autouse=True)
def light_passwords():
    """Hashing is slow on purpose. Here nobody guesses, and everybody signs in."""
    light = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(security, "_hasher", light)
        yield


@pytest.fixture
def make_api(make_bench, redis_url) -> Iterator[Callable[..., Api]]:
    """For tests that need other settings than usual."""
    made: list[Api] = []

    def make(**settings) -> Api:
        bench = make_bench(redis_url=redis_url, **settings)
        made.append(Api(create_app(bench.runtime), bench))
        return made[-1]

    yield make
    for api in made:
        api.app.state.limiter.close()


@pytest.fixture
def api(make_api) -> Api:
    return make_api()


@pytest.fixture
def reviewer(api) -> TestClient:
    return api.signed_in(Role.REVIEWER)
