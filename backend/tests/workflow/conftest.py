import pytest

from docintel.db.models import User
from tests.support.bench import *  # noqa: F403
from tests.support.services import *  # noqa: F403


@pytest.fixture
def ana(database):
    """Somebody who reviews."""
    with database.session() as session, session.begin():
        user = User(email="ana@example.com", name="Ana", role="reviewer", password_hash="x")
        session.add(user)
    return user.id
