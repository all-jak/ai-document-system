"""What goes into the log, and what must never go there."""

import logging

import pytest
import structlog

from docintel.logs import configure_logging
from docintel.settings import Settings


@pytest.fixture
def log(capsys):
    """Sets logging up as a server does, and puts it back afterwards."""
    root = logging.getLogger()
    before = root.handlers, root.level, structlog.get_config()

    def configured(**settings) -> structlog.stdlib.BoundLogger:
        configure_logging(Settings(**settings, _env_file=None))
        return structlog.get_logger("docintel.test")

    yield configured
    root.handlers, root.level = before[:2]
    structlog.configure(**before[2])


def sign_in(password: str) -> None:
    raise RuntimeError("the database can't be reached")


@pytest.mark.parametrize("log_json", [True, False])
def test_an_error_is_logged_without_the_values_around_it(log, capsys, log_json):
    secret = "-".join(["correct", "horse", "battery"])
    logger = log(log_json=log_json)
    try:
        sign_in(secret)
    except RuntimeError:
        logger.exception("request_failed")
        logging.getLogger("uvicorn.error").exception("the server's own words")
    written = capsys.readouterr().err
    assert written.count("the database can't be reached") >= 2
    assert "sign_in" in written  # where it happened
    assert secret not in written
