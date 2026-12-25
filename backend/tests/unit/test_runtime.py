"""What a process loads, and when."""

import subprocess
import sys

import pytest

from docintel.extraction.errors import AiError
from docintel.runtime import Runtime
from docintel.settings import Settings


def runtime(**settings) -> Runtime:
    given = Settings(_env_file=None, **settings)
    return Runtime(given, queue=None, live=None)


def test_the_settings_name_the_ai_model():
    asked = runtime(ai_model="openai:gpt-x", ai_api_key="a key", ai_requests_at_once=3)
    assistant = asked.assistant
    try:
        assert (assistant.name, assistant.at_once) == ("gpt-x", 3)
        assert asked.assistant is assistant
    finally:
        assistant.close()


def test_without_a_model_it_says_what_to_set():
    with pytest.raises(AiError, match="DOCINTEL_AI_MODEL"):
        runtime().assistant  # noqa: B018


def test_the_web_server_starts_without_the_libraries_that_only_workers_need():
    heavy = ("pydantic_ai", "rapidocr", "onnxruntime", "fastembed")
    code = (
        f"import sys, docintel.api.app;print(*(name for name in {heavy!r} if name in sys.modules))"
    )
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert run.stdout.split() == []
