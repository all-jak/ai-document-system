"""Doing several things at the same time that mostly wait, such as questions to the AI model."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextvars import copy_context
from itertools import islice

type Task[T] = tuple[int, Callable[[], T]]
"""Something to do, and the number that it goes by."""
type Results[T] = list[tuple[int, T | Exception]]
"""What came of some tasks, or what went wrong with them."""


def at_once[T](
    tasks: Iterable[Task[T]], most: int, *, ends: Callable[[Exception], bool]
) -> Iterator[Results[T]]:
    """Do up to ``most`` tasks at a time, and give their results as they come.

    After an error that ``ends`` it all, no more are started. It is one of the results like any
    other, and is raised when those under way are over and have been taken care of.
    """
    waiting = iter(tasks)
    under_way: dict[Future[T], int] = {}
    end: Exception | None = None
    with ThreadPoolExecutor(most, thread_name_prefix="ask") as pool:
        while True:
            if end is None:
                for number, task in islice(waiting, most - len(under_way)):
                    under_way[pool.submit(copy_context().run, task)] = number
            if not under_way:
                break
            done, _ = wait(under_way, return_when=FIRST_COMPLETED)
            results: Results[T] = []
            for future in done:
                number = under_way.pop(future)
                try:
                    results.append((number, future.result()))
                except Exception as error:
                    results.append((number, error))
                    if end is None and ends(error):
                        end = error
            yield results
    if end:
        raise end
