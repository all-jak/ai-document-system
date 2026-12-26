"""Real PostgreSQL and Redis for the service tests.

``DOCINTEL_TEST_DATABASE_URL`` and ``DOCINTEL_TEST_REDIS_URL`` lead to servers that run
already. Without them, an embedded PostgreSQL and a local ``redis-server`` are started.
"""

from tests.support.services import *  # noqa: F403
