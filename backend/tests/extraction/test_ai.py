"""Asking an AI model, whichever provider it comes from."""

import asyncio
import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
import structlog
from pydantic import BaseModel, ConfigDict
from pydantic_ai import models
from pydantic_ai.exceptions import (
    ContentFilterError,
    ModelAPIError,
    ModelRequestRejectedError,
    ModelRequestTimeout,
    ModelTimeoutError,
)
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from docintel.extraction import ai
from docintel.extraction.ai import Picture, Task, choose_model
from docintel.extraction.errors import AiError
from docintel.settings import Settings
from tests.support.ai import *  # noqa: F403
from tests.support.ai import StandIn, completion, web_server


class Colour(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    is_dark: bool | None


NAME_IT = Task("colour", "Name the colour.", Colour)
BLUE = {"name": "blue", "is_dark": None}


def settings(**given) -> Settings:
    return Settings(_env_file=None, **given)


# --- Setting it up ---------------------------------------------------------------


@pytest.mark.parametrize(
    "model",
    [
        "openai:gpt-any",
        "anthropic:claude-any",
        "google:gemini-any",
        "mistral:mistral-any",
        "groq:llama-any",
        "openrouter:some/model",
        "deepseek:deepseek-any",
    ],
)
def test_every_provider_is_set_up_with_a_name_and_a_key(model):
    chosen = choose_model(settings(ai_model=model, ai_api_key="secret-key"))

    assert chosen.model_name == model.partition(":")[2]


@pytest.mark.parametrize("empty", [None, "", "  "])
def test_without_a_model_nothing_can_be_read(empty):
    with pytest.raises(AiError) as caught:
        choose_model(settings(ai_model=empty, ai_api_key="secret-key"))

    assert caught.value.code == "not_set_up"
    assert "DOCINTEL_AI_MODEL" in caught.value.message
    assert (caught.value.temporary, caught.value.always) == (False, True)


@pytest.mark.parametrize(
    ("given", "says"),
    [
        ({"ai_model": "openai:gpt-any"}, "DOCINTEL_AI_API_KEY"),
        ({"ai_model": "gpt-any", "ai_api_key": "secret-key"}, "provider:model"),
        ({"ai_model": "nobody:gpt-any", "ai_api_key": "secret-key"}, "provider:model"),
        ({"ai_model": "openai:", "ai_api_key": "secret-key"}, "provider:model"),
        ({"ai_model": "openai-compatible:mine"}, "DOCINTEL_AI_BASE_URL"),
    ],
)
def test_the_message_says_which_setting_is_wrong(given, says, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(AiError) as caught:
        choose_model(settings(**given))

    assert caught.value.code == "not_set_up"
    assert says in caught.value.message
    assert "secret-key" not in caught.value.message


def test_the_key_is_not_shown_with_the_other_settings():
    given = settings(ai_model="openai:gpt-any", ai_api_key="secret-key")

    assert "secret-key" not in repr(given)
    assert "secret-key" not in given.model_dump_json()


# --- Asking ----------------------------------------------------------------------


def test_the_answer_has_the_form_that_was_asked_for(make_assistant):
    model = StandIn(lambda _: BLUE)

    answer = make_assistant(model).ask(NAME_IT, "The sky")

    assert answer == Colour(name="blue", is_dark=None)
    assert model.asked[0].instructions == "Name the colour."
    assert model.asked[0].text == "The sky"


def test_pictures_go_along_with_what_they_show(make_assistant):
    model = StandIn(lambda _: BLUE)

    make_assistant(model).ask(NAME_IT, "The sky", [Picture("Page 1", b"jpeg")])

    assert model.asked[0].pictures == [b"jpeg"]
    assert model.asked[0].text == "Page 1\nThe sky"


def test_an_answer_in_the_wrong_form_is_asked_for_again(make_assistant):
    model = StandIn(lambda asked: BLUE if asked.complaint else {"name": 7})

    assert make_assistant(model).ask(NAME_IT, "The sky").name == "blue"
    assert len(model.asked) == 2


def test_the_model_learns_what_is_wrong_with_its_answer(make_assistant):
    model = StandIn(lambda asked: BLUE if asked.complaint else {"name": "green", "is_dark": None})

    def check(answer: Colour) -> str | None:
        return "It is not green." if answer.name == "green" else None

    assert make_assistant(model).ask(NAME_IT, "The sky", check=check).name == "blue"
    assert model.asked[1].complaint == "It is not green."


def test_an_answer_that_never_fits_is_not_used(make_assistant):
    model = StandIn(lambda _: {"name": 7})

    with pytest.raises(AiError) as caught:
        make_assistant(model).ask(NAME_IT, "The sky")

    assert caught.value.code == "unusable"
    assert not caught.value.temporary
    assert len(model.asked) == 3


def test_no_more_questions_are_asked_at_once_than_allowed(make_assistant):
    waiting, most = [], []
    together = asyncio.Barrier(3)

    async def respond(_, info):
        waiting.append(1)
        most.append(len(waiting))
        # Stay until three are under way, however late the others arrive, and then a moment
        # longer, in which a fourth would show if it were let in.
        async with asyncio.timeout(10):
            await together.wait()
        await asyncio.sleep(0.01)
        waiting.pop()
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, BLUE)])

    assistant = make_assistant(FunctionModel(respond), at_once=3)
    with ThreadPoolExecutor(12) as pool:
        list(pool.map(lambda _: assistant.ask(NAME_IT, "The sky"), range(12)))

    assert (len(most), max(most)) == (12, 3)


def test_questions_from_several_threads_are_asked_at_the_same_time(make_assistant):
    everybody = asyncio.Barrier(4)

    async def answer(_, info):
        async with asyncio.timeout(10):
            await everybody.wait()
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, BLUE)])

    assistant = make_assistant(FunctionModel(answer))
    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(lambda text: assistant.ask(NAME_IT, text), ["The sky"] * 4))

    assert [one.name for one in answers] == ["blue"] * 4


# --- When it goes wrong ----------------------------------------------------------

PROVIDERS = [
    "openai:gpt-any",
    "openai-compatible:mine",
    "anthropic:claude-any",
    "google:gemini-any",
    "mistral:mistral-any",
    "groq:llama-any",
    "openrouter:some/model",
    "ollama:llama-any",
]


@pytest.fixture
def connected(provider, make_assistant):
    def make(model: str):
        given = settings(ai_model=model, ai_api_key="secret-key", ai_base_url=provider.url)
        return make_assistant(choose_model(given))

    return make


@pytest.mark.parametrize("model", PROVIDERS)
@pytest.mark.parametrize(
    ("status", "code", "temporary", "always"),
    [
        (401, "not_authorised", False, True),
        (403, "not_authorised", False, True),
        (404, "unknown_model", False, True),
        (400, "rejected", False, False),
        (429, "rate_limited", True, False),
        (500, "unavailable", True, False),
        (503, "unavailable", True, False),
    ],
)
def test_every_provider_s_refusals_mean_the_same(
    model, status, code, temporary, always, provider, connected
):
    provider.answer(status, {"error": {"message": "No.", "type": "no", "code": None}})

    with pytest.raises(AiError) as caught:
        connected(model).ask(NAME_IT, "The sky")

    assert (caught.value.code, caught.value.temporary) == (code, temporary)
    assert caught.value.always is always
    assert "secret-key" not in caught.value.message
    assert len(provider.requests) == (5 if temporary else 1)


def test_used_up_credit_is_no_passing_problem(provider, connected):
    provider.answer(429, {"error": {"message": "Pay.", "code": "insufficient_quota"}})

    with pytest.raises(AiError) as caught:
        connected("openai:gpt-any").ask(NAME_IT, "The sky")

    assert caught.value.code == "out_of_credit"
    assert (caught.value.temporary, caught.value.always) == (False, True)
    assert len(provider.requests) == 1


def test_a_passing_problem_is_waited_for(provider, connected):
    provider.answer(429, {"error": {"message": "Slow down."}}, retry_after="0")
    provider.answer(503, {"error": {"message": "Busy."}})
    provider.answer(200, completion("final_result", BLUE))

    assert connected("openai-compatible:mine").ask(NAME_IT, "The sky").name == "blue"


def test_a_long_pause_is_not_waited_for_here(provider, connected):
    """The question would keep a worker from all others in the meantime."""
    provider.answer(429, {"error": {"message": "Slow down."}}, retry_after="600")

    with pytest.raises(AiError) as caught:
        connected("openai-compatible:mine").ask(NAME_IT, "The sky")

    assert (caught.value.code, caught.value.wait) == ("rate_limited", 600)
    assert len(provider.requests) == 1


def test_a_server_of_one_s_own_needs_an_address_and_no_key(provider, make_assistant):
    provider.answer(200, completion("final_result", BLUE))
    model = choose_model(settings(ai_model="openai-compatible:mine", ai_base_url=provider.url))

    answer = make_assistant(model).ask(NAME_IT, "The sky", [Picture("Page 1", b"jpeg")])

    assert answer.name == "blue"
    path, _, body = provider.requests[0]
    assert path == "/chat/completions"
    assert body["model"] == "mine"
    assert "image_url" in json.dumps(body["messages"])


def test_openai_is_told_not_to_keep_the_documents(provider, connected):
    """Otherwise it does for a month. Others may not know this setting and refuse it."""
    provider.answer(400, {"error": {"message": "No."}})
    for model in ("openai:gpt-any", "openrouter:some/model", "openai-compatible:mine"):
        with pytest.raises(AiError):
            connected(model).ask(NAME_IT, "The sky")

    assert [body.get("store") for _, _, body in provider.requests] == [False, None, None]


def test_the_key_goes_to_the_provider(provider, connected):
    provider.answer(200, completion("final_result", BLUE))

    connected("openai-compatible:mine").ask(NAME_IT, "The sky")

    assert provider.requests[0][1]["authorization"] == "Bearer secret-key"


def test_nobody_at_the_address_is_a_passing_problem(make_assistant, monkeypatch):
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", True)
    given = settings(ai_model="openai-compatible:mine", ai_base_url="http://127.0.0.1:1")
    assistant = make_assistant(choose_model(given), attempts=1)

    with pytest.raises(AiError) as caught:
        assistant.ask(NAME_IT, "The sky")

    assert (caught.value.code, caught.value.temporary) == ("unavailable", True)


@pytest.mark.parametrize(
    "error", [ModelTimeoutError("mine", "timed out"), ModelRequestTimeout("mine", 900)]
)
def test_an_answer_that_takes_too_long_is_not_waited_for_twice(error, make_assistant):
    model = StandIn(lambda _: error)

    with pytest.raises(AiError) as caught:
        make_assistant(model).ask(NAME_IT, "The sky")

    assert (caught.value.code, caught.value.temporary) == ("too_slow", True)
    assert len(model.asked) == 1


@pytest.mark.parametrize(
    "model", ["openai-compatible:mine", "anthropic:claude-any", "google:gemini-any"]
)
def test_a_provider_that_never_answers_is_too_slow(model, make_assistant, monkeypatch):
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", True)
    monkeypatch.setitem(ai._LIMITS, "timeout", 0.3)
    is_over = threading.Event()

    def respond(*_):
        is_over.wait(10)
        return 500, {}, {}

    with web_server(respond) as address:
        given = settings(ai_model=model, ai_api_key="secret-key", ai_base_url=address)
        with pytest.raises(AiError) as caught:
            make_assistant(choose_model(given)).ask(NAME_IT, "The sky")
        is_over.set()

    assert caught.value.code == "too_slow"


@pytest.mark.parametrize(
    ("error", "code", "temporary"),
    [
        (ContentFilterError("refused"), "refused", False),
        (ModelAPIError("mine", "something new"), "unavailable", True),
    ],
)
def test_other_refusals(error, code, temporary, make_assistant):
    model = StandIn(lambda _: error)

    with pytest.raises(AiError) as caught:
        make_assistant(model).ask(NAME_IT, "The sky")

    assert (caught.value.code, caught.value.temporary) == (code, temporary)


@pytest.mark.parametrize("model", PROVIDERS)
@pytest.mark.parametrize(
    ("status", "message"),
    [
        (400, "The AI provider rejected the request."),
        (
            403,
            "The AI provider did not accept the key. Check DOCINTEL_AI_API_KEY and start the "
            "app again.",
        ),
        (
            404,
            "The AI provider did not find the model “{}”. Check DOCINTEL_AI_MODEL and start the "
            "app again.",
        ),
        (429, "The AI provider's rate limit was reached."),
    ],
)
def test_a_refusal_is_explained_in_the_provider_s_words(
    model, status, message, provider, connected
):
    """Or nobody could find out what is wrong with a model that was just set up."""
    provider.answer(status, {"error": {"message": "Not in\n your country.", "type": "no"}})

    with pytest.raises(AiError) as caught:
        connected(model).ask(NAME_IT, "The sky")

    said = " It said: “Not in your country.”"
    assert caught.value.message == message.format(model.partition(":")[2]) + said


def test_a_key_in_the_provider_s_words_is_not_shown(provider, connected):
    key = "not-a-real-key_0123456789_abcdefghijkl"
    words = "Permission denied: Consumer 'api_key:{}' has been suspended."
    provider.answer(403, {"error": {"message": words.format(key)}})

    with pytest.raises(AiError) as caught:
        connected("google:gemini-any").ask(NAME_IT, "The sky")

    assert f"“{words.format('…')}”" in caught.value.message


@pytest.mark.parametrize(
    ("body", "said"),
    [
        ({"error": "no tools"}, " It said: “no tools”"),
        ('{"message": "no tools"}', " It said: “no tools”"),
        ({"error": {"message": "no " * 99}}, f" It said: “{('no ' * 99)[:199]}…”"),
        ({"detail": [{"msg": "no", "input": "The sky"}]}, ""),
        ("<html><body>Bad request</body></html>", ""),
        ({"error": None}, ""),
        (None, ""),
    ],
)
def test_the_words_are_found_in_whatever_form_they_come(body, said, make_assistant):
    model = StandIn(lambda _: ModelRequestRejectedError("mine", "no", body=body))

    with pytest.raises(AiError) as caught:
        make_assistant(model).ask(NAME_IT, "The sky")

    assert caught.value.message == f"The AI provider rejected the request.{said}"


PRINTED = "Acme Ltd owes 512.30"


@pytest.mark.parametrize("model", PROVIDERS)
@pytest.mark.parametrize(
    "body",
    [
        {"error": {"message": f"What is “{PRINTED}”?", "type": "no", "code": None}},
        {"detail": [{"loc": ["body", "messages"], "msg": "no", "input": PRINTED}]},
    ],
)
def test_nothing_that_a_provider_repeats_gets_into_the_log(model, body, provider, connected):
    provider.answer(400, body)

    with structlog.testing.capture_logs() as lines, pytest.raises(AiError):
        connected(model).ask(NAME_IT, PRINTED)

    [line] = lines
    assert (line["event"], line["code"], line["status"]) == ("ai_failed", "rejected", 400)
    assert "512.30" not in str(line)


def test_an_answer_that_cannot_be_used_does_not_get_into_the_log(make_assistant):
    model = StandIn(lambda _: {"name": 7, "is_dark": PRINTED})

    with structlog.testing.capture_logs() as lines, pytest.raises(AiError):
        make_assistant(model).ask(NAME_IT, PRINTED)

    assert [line["code"] for line in lines] == ["unusable"]
    assert "512.30" not in str(lines)


def test_the_library_neither_advertises_nor_looks_for_updates(tmp_path):
    """It would do both when it is used at a terminal or by a coding agent."""
    script = """
from pydantic_ai.models.test import TestModel
from docintel.extraction.ai import Assistant, Task
from pydantic import BaseModel
class Any(BaseModel):
    name: str
assistant = Assistant(TestModel())
assistant.ask(Task("any", "Name it.", Any), "It")
assistant.close()
"""
    hidden = ("PYTEST", "CI", "PYDANTIC_AI")
    known = {name: value for name, value in os.environ.items() if not name.startswith(hidden)}
    folders = dict.fromkeys(("LOCALAPPDATA", "XDG_CACHE_HOME", "HOME"), str(tmp_path))
    done = subprocess.run(
        [sys.executable, "-c", script],
        env={**known, **folders, "CLAUDECODE": "1"},
        capture_output=True,
        text=True,
        check=True,
    )

    assert done.stderr == ""
    assert list(tmp_path.rglob("*version*")) == []
