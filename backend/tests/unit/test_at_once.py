"""Several tasks at the same time, and what becomes of them when one goes wrong."""

import threading

import pytest

from docintel.extraction.at_once import at_once


def fail(error):
    raise error


def run(tasks, most, ends):
    given = {}
    try:
        for results in at_once(tasks, most, ends=ends):
            given |= dict(results)
    except Exception as error:
        return given, error
    return given, None


def test_a_task_that_fails_is_a_result_like_any_other():
    wrong = ValueError("odd")
    tasks = [(1, lambda: "one"), (2, lambda: fail(wrong)), (3, lambda: "three")]
    assert run(tasks, 1, ends=lambda _: False) == ({1: "one", 2: wrong, 3: "three"}, None)


def test_after_an_error_that_ends_it_only_what_is_under_way_is_finished():
    down = ConnectionError("nobody there")
    has_failed, started = threading.Event(), []

    def slow():
        assert has_failed.wait(10)
        return "one"

    def broken():
        has_failed.set()
        raise down

    def tasks():
        for number, task in enumerate((slow, broken, lambda: "three"), start=1):
            started.append(number)
            yield number, task

    given, error = run(tasks(), 2, ends=lambda error: error is down)
    assert (given, error) == ({1: "one", 2: down}, down)
    assert started == [1, 2]


@pytest.mark.parametrize("count", [0, 7])
def test_no_more_are_under_way_than_allowed(count):
    under_way, most, lock = 0, 0, threading.Lock()

    def task():
        nonlocal under_way, most
        with lock:
            under_way += 1
            most = max(most, under_way)
        threading.Event().wait(0.01)
        with lock:
            under_way -= 1

    given, _ = run([(number, task) for number in range(count)], 3, ends=lambda _: True)
    assert len(given) == count
    assert most <= 3
