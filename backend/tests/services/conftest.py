"""Real PostgreSQL and Redis for the service tests.

CI passes ``DOCINTEL_TEST_DATABASE_URL`` and ``DOCINTEL_TEST_REDIS_URL``. Without
them, an embedded PostgreSQL and a local ``redis-server`` are started.
"""

from tests.support.services import *  # noqa: F403
