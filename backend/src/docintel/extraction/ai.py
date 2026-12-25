"""Asking an AI model to read. Any provider will do: the settings name one and hold its key.

A question is a text, perhaps with pictures, and an answer always has the form that was asked
for. What goes wrong is told in the same few words whichever provider it was.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from collections.abc import Callable, Coroutine, Sequence
from dataclasses import dataclass
from importlib import resources
from typing import Any

import pydantic_ai
import structlog
from pydantic import BaseModel
from pydantic_ai import Agent, BinaryContent, ModelRetry, RunContext
from pydantic_ai.capabilities import TRANSIENT_MODEL_ERRORS, RetryOnModelErrors
from pydantic_ai.exceptions import (
    AgentRunError,
    ContentFilterError,
    ModelAPIError,
    ModelAuthenticationError,
    ModelContextWindowExceededError,
    ModelNotFoundError,
    ModelQuotaExceededError,
    ModelRateLimitError,
    ModelRequestRejectedError,
    ModelRequestTimeout,
    ModelTimeoutError,
    OutputTokenLimitExceeded,
    UserError,
)
from pydantic_ai.messages import UserContent
from pydantic_ai.models import Model, infer_model
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIResponsesModelSettings
from pydantic_ai.providers import infer_provider_class
from pydantic_ai.providers.openai_compatible import OpenAICompatibleProvider
from pydantic_ai.settings import ModelSettings

from docintel.extraction.errors import AiError
from docintel.settings import Settings

log = structlog.get_logger(__name__)

pydantic_ai.BANNER_ENABLED = False  # ty: ignore[invalid-assignment]
"""The library would show it at a terminal, and then look for updates on the internet."""

OWN_SERVER = "openai-compatible"
"""In place of a provider: a server that is asked the way OpenAI is, such as vLLM."""

LONGEST_WAIT = 60.0
"""Seconds. When a provider asks for more patience than that, the job is put back instead."""
_LIMITS = ModelSettings(timeout=600, request_timeout=900)
"""Seconds for one attempt, and for all of them with the waits in between."""
_NOT_KEPT = OpenAIResponsesModelSettings(openai_store=False)
"""OpenAI keeps every question for a month unless it is told not to."""
_LIKE_A_KEY = re.compile(r"[\w-]{30,}")


@dataclass(frozen=True)
class Task[T: BaseModel]:
    """One kind of question: what the model is told, and the form its answer has to have."""

    name: str
    instructions: str
    answer: type[T]


@dataclass(frozen=True)
class Picture:
    title: str
    jpeg: bytes


type Check[T] = Callable[[T], str | None]
"""Says what is wrong with an answer, so that the model can put it right."""


def prompt(name: str) -> str:
    """The instructions in one of the files beside this module."""
    file = resources.files("docintel.extraction").joinpath(f"prompts/{name}.md")
    return file.read_text("utf-8").strip()


def in_short(text: str) -> str:
    """For a person to read, whatever the model or a document had to do with it."""
    words = " ".join(text.split())
    return f"{words[:199]}…" if len(words) > 200 else words


class Assistant:
    """Puts questions to one model.

    They may come from several threads at once, and no more than ``at_once`` are under way at any
    time. All of them run in a single event loop, because a connection to the provider can only
    be used in the loop that opened it.
    """

    def __init__(
        self, model: Model, *, at_once: int = 8, attempts: int = 5, first_delay: float = 1.0
    ) -> None:
        self.name = model.model_name
        self.at_once = at_once
        self._turn = asyncio.Semaphore(at_once)
        self._model = model
        self._retry = RetryOnModelErrors(
            retry_on=_is_worth_a_moment,
            max_attempts=attempts,
            initial_delay=first_delay,
            max_delay=LONGEST_WAIT,
        )
        self._agents: dict[Task, Agent[Any, Any]] = {}
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, name="ai", daemon=True)
        self._thread.start()
        self._wait_for(model.__aenter__())

    def close(self) -> None:
        self._wait_for(self._model.__aexit__(None, None, None))
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join()
        self._loop.close()

    def _wait_for[T](self, work: Coroutine[Any, Any, T]) -> T:
        return asyncio.run_coroutine_threadsafe(work, self._loop).result()

    def ask[T: BaseModel](
        self,
        task: Task[T],
        text: str,
        pictures: Sequence[Picture] = (),
        check: Check[T] | None = None,
    ) -> T:
        """The model's answer. If it doesn't have the right form or the ``check`` complains, the
        model is told so and asked again, up to two times."""
        content: list[UserContent] = []
        for picture in pictures:
            content += [picture.title, BinaryContent(picture.jpeg, media_type="image/jpeg")]
        return self._wait_for(self._answer(task, [*content, text], check))

    async def _answer[T: BaseModel](
        self, task: Task[T], content: Sequence[UserContent], check: Check[T] | None
    ) -> T:
        async with self._turn:
            started = time.monotonic()
            try:
                result = await self._agent(task).run(content, deps=check)
            except (AgentRunError, UserError) as error:
                problem = _problem(error, self.name)
                # Without the message: it may repeat what stands in the document.
                log.warning(
                    "ai_failed",
                    task=task.name,
                    model=self.name,
                    code=problem.code,
                    error=type(error).__name__,
                    status=getattr(error, "status_code", None),
                    provider_code=getattr(error, "provider_error_code", None),
                )
                raise problem from error
        log.info(
            "ai_answered",
            task=task.name,
            model=self.name,
            seconds=round(time.monotonic() - started, 1),
            requests=result.usage.requests,
            input_tokens=result.usage.input_tokens,
            output_tokens=result.usage.output_tokens,
        )
        return result.output

    def _agent[T: BaseModel](self, task: Task[T]) -> Agent[Any, T]:
        if task not in self._agents:
            settings = _LIMITS | _NOT_KEPT if self._model.system == "openai" else _LIMITS
            agent: Agent[Any, T] = Agent(
                self._model,
                output_type=task.answer,
                instructions=task.instructions,
                model_settings=settings,
                retries=2,
                capabilities=[self._retry],
            )
            agent.output_validator(_checked)
            self._agents[task] = agent
        return self._agents[task]


def _checked[T](context: RunContext[Check[T] | None], answer: T) -> T:
    complaint = context.deps(answer) if context.deps else None
    if complaint:
        raise ModelRetry(complaint)
    return answer


def _is_worth_a_moment(error: Exception) -> bool:
    """Whether to ask again right away. What took too long would do so again, and others wait."""
    return isinstance(error, TRANSIENT_MODEL_ERRORS) and not isinstance(error, ModelTimeoutError)


def _problem(error: Exception, model: str) -> AiError:
    match error:
        case ModelAuthenticationError():
            return AiError(
                "not_authorised",
                "The AI provider did not accept the key. Check DOCINTEL_AI_API_KEY and start the "
                f"app again.{_said(error)}",
                always=True,
            )
        case ModelNotFoundError():
            return AiError(
                "unknown_model",
                f"The AI provider did not find the model “{model}”. Check DOCINTEL_AI_MODEL and "
                f"start the app again.{_said(error)}",
                always=True,
            )
        case ModelQuotaExceededError():
            return AiError(
                "out_of_credit",
                f"The account with the AI provider has no credit or quota left.{_said(error)}",
                always=True,
            )
        case ModelRateLimitError():
            return AiError(
                "rate_limited",
                f"The AI provider's rate limit was reached.{_said(error)}",
                temporary=True,
                wait=error.retry_after or 0,
            )
        case ModelContextWindowExceededError() | OutputTokenLimitExceeded():
            return AiError("too_long", "The document is too long for the AI model.")
        case ContentFilterError():
            return AiError("refused", "The AI model declined to read this.")
        case ModelRequestRejectedError():
            return AiError("rejected", f"The AI provider rejected the request.{_said(error)}")
        case UserError():
            return AiError("rejected", "The AI provider can't be asked like this.")
        case ModelTimeoutError() | ModelRequestTimeout():
            return AiError("too_slow", "The AI model did not answer in time.", temporary=True)
        case ModelAPIError():
            return AiError(
                "unavailable",
                "The AI model could not be reached.",
                temporary=True,
                wait=error.retry_after or 0,
            )
        case _:
            return AiError("unusable", "The AI model's answer could not be used.")


def _said(error: ModelAPIError) -> str:
    """The provider's own words, from which people learn what is wrong with a model or an
    account. Some repeat the key in them, which is nobody's business."""
    try:
        found = json.loads(error.body) if isinstance(error.body, str) else error.body
    except ValueError:
        return ""
    for name in ("error", "message"):
        if isinstance(found, dict):
            found = found.get(name, found)
    if not isinstance(found, str):
        return ""
    return f" It said: “{in_short(_LIKE_A_KEY.sub('…', found))}”"


# --- Setting it up ---------------------------------------------------------------


def choose_model(settings: Settings) -> Model:
    """The model that the settings name."""
    name = (settings.ai_model or "").strip()
    key = settings.ai_api_key.get_secret_value().strip() if settings.ai_api_key else ""
    address = (settings.ai_base_url or "").strip()
    if not name:
        raise _not_set_up(
            "No AI model is set up, so nothing can be read. Set DOCINTEL_AI_MODEL and "
            "DOCINTEL_AI_API_KEY"
        )
    provider, _, model = name.partition(":")
    if not provider or not model:
        raise _unknown(name)
    if provider == OWN_SERVER:
        if not address:
            raise _not_set_up("Set DOCINTEL_AI_BASE_URL to the address of the AI server")
        own = OpenAICompatibleProvider(OWN_SERVER, base_url=address, api_key=key or None)
        return OpenAIChatModel(model, provider=own)
    given = {"api_key": key, "base_url": address}
    given = {setting: value for setting, value in given.items() if value}
    try:
        return infer_model(name, lambda called: infer_provider_class(called)(**given))
    except (ValueError, ImportError, TypeError) as error:
        raise _unknown(name) from error
    except UserError as error:
        is_address = bool(key) or provider == "ollama"
        missing = "BASE_URL to the address of" if is_address else "API_KEY to the key from"
        raise _not_set_up(f"Set DOCINTEL_AI_{missing} the AI provider “{provider}”") from error


def _unknown(name: str) -> AiError:
    return _not_set_up(
        f"DOCINTEL_AI_MODEL is “{name}”, which names no AI model that can be used. Write it as "
        "provider:model"
    )


def _not_set_up(what_to_do: str) -> AiError:
    return AiError("not_set_up", f"{what_to_do}, and start the app again.", always=True)
