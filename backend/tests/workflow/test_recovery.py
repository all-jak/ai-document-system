from datetime import timedelta

import pytest
from pydantic_ai.exceptions import (
    ContentFilterError,
    ModelAPIError,
    ModelAuthenticationError,
    ModelQuotaExceededError,
    ModelRateLimitError,
    ModelTimeoutError,
)
from sqlalchemy import func, select, update

from docintel.db.models import Chunk, Job, Meaning
from docintel.db.types import DocumentStatus, EventLevel, JobKind, JobStatus, ReviewStatus
from docintel.processing import extracting, jobs, steps
from docintel.processing.jobs import LeaseLost
from docintel.services import documents
from tests.support import papers
from tests.support.bench import WordHashes
from tests.support.files import invoice_pdf, text_pdf
from tests.support.papers import Paper

pytestmark = pytest.mark.services


class Unreliable:
    """Fails a number of times before it works."""

    def __init__(self, failures):
        self.failures = failures

    def __call__(self, asked):
        if self.failures:
            self.failures -= 1
            return ModelAPIError("stand-in", "nobody there")
        return papers.answer(asked)


def age(bench, job_id, **moments):
    """Move the timestamps of a job into the past."""
    with bench.runtime.database.session() as session, session.begin():
        values = {
            name: func.now() - timedelta(minutes=minutes) for name, minutes in moments.items()
        }
        session.execute(update(Job).where(Job.id == job_id).values(**values))


def test_a_temporary_problem_is_tried_again_with_growing_pauses(make_bench):
    bench = make_bench(Unreliable(2), retry_delay_seconds=10)
    document_id = bench.process("march.pdf", invoice_pdf(3))
    assert bench.document(document_id).status is DocumentStatus.COMPLETED
    assert len(bench.records(document_id)) == 1
    [job] = bench.jobs(document_id, JobKind.EXTRACT)
    assert (job.status, job.attempt) == (JobStatus.DONE, 3)
    delays = [delay for kind, _, delay in bench.queue.sent if kind is JobKind.EXTRACT]
    assert delays[0] == 0
    assert 5 <= delays[1] <= 10 <= delays[2] <= 20
    warnings = [e for e in bench.events(document_id) if e.level is EventLevel.WARNING]
    assert len(warnings) == 2
    assert "The AI model could not be reached." in warnings[0].message


def test_what_could_not_be_added_to_search_is_not_said_to_be_there(make_bench):
    class NoModel(WordHashes):
        def embed(self, texts):
            raise RuntimeError("there is no model")

    bench = make_bench(max_attempts=1)
    bench.runtime.embedder = NoModel()
    document_id = bench.process("letter.pdf", text_pdf(["Dear partner,"]))
    messages = [event.message for event in bench.events(document_id)]
    assert messages[-1].startswith("Adding to search failed.")


def test_a_lasting_problem_stops_after_the_last_attempt(make_bench):
    bench = make_bench(Unreliable(99), max_attempts=3, invoices_per_job=1)
    document_id = bench.process("march.pdf", invoice_pdf(3))
    [job] = bench.jobs(document_id, JobKind.EXTRACT)
    assert (job.status, job.attempt, job.error_code) == (JobStatus.FAILED, 3, "unavailable")
    document = bench.document(document_id)
    assert document.status is DocumentStatus.NEEDS_REVIEW
    [issue] = bench.issues(document_id)
    assert issue.code == "extraction_failed"
    assert "page 1" in issue.message
    # The text was read, so the document can still be found.
    assert document.indexed_at


def test_an_invoice_is_not_asked_about_again_because_of_the_next_one(make_bench):
    left = [ModelAPIError("stand-in", "nobody there")]

    def answering(asked):
        return left.pop() if asked.pages == [2] and left else papers.answer(asked)

    bench = make_bench(answering, ai_requests_at_once=1)
    document_id = bench.process("batch.pdf", invoice_pdf(1, 2, 3, 4))
    assert len(bench.records(document_id)) == 4
    # Whatever is wrong with the service would be wrong with the third one as well. The second
    # one goes last after that, because it may have been its own fault.
    assert [asked.pages for asked in bench.asked("invoice")] == [[1], [2], [3], [4], [2]]


def fails_at_page(number, error, times=99):
    left = [error] * times

    def answering(asked):
        is_there = asked.task == "invoice" and asked.pages[0] == number
        return left.pop() if is_there and left else papers.answer(asked)

    return answering


@pytest.mark.parametrize("kind", [ModelAPIError, ModelRateLimitError])
def test_an_invoice_that_always_fails_does_not_keep_the_others_from_being_read(make_bench, kind):
    """For example one that is larger than what the account may send in a minute."""
    model = fails_at_page(1, kind("stand-in", "no"))
    bench = make_bench(model, max_attempts=2, ai_requests_at_once=1)
    document_id = bench.process("batch.pdf", invoice_pdf(1, 2, 3))
    assert [record.first_page for record in bench.records(document_id)] == [2, 3]
    [issue] = bench.issues(document_id)
    assert (issue.code, issue.actual) == ("extraction_failed", "1")


def test_what_was_read_before_the_credit_ran_out_is_checked_all_the_same(make_bench):
    """People can work with it at once, so they have to be told what is wrong with it."""
    model = fails_at_page(3, ModelQuotaExceededError("stand-in", "pay first"))
    bench = make_bench(model, ai_requests_at_once=1)
    bench.process("earlier.pdf", invoice_pdf(1))
    document_id = bench.process("batch.pdf", invoice_pdf(1, 2, 3))
    document = bench.document(document_id)
    assert (document.status, document.error_code) == (DocumentStatus.FAILED, "out_of_credit")
    copy, other = bench.records(document_id)
    assert copy.review_status is ReviewStatus.NEEDS_REVIEW
    assert other.review_status is ReviewStatus.PASSED
    assert [(i.record_id, i.code) for i in bench.issues(document_id)] == [
        (copy.id, "duplicate_invoice")
    ]


def test_an_answer_that_takes_too_long_says_nothing_about_the_next_ones(make_bench):
    model = fails_at_page(1, ModelTimeoutError("stand-in", "timed out"))
    bench = make_bench(model, max_attempts=1, ai_requests_at_once=1)
    document_id = bench.process("batch.pdf", invoice_pdf(1, 2, 3))
    assert [record.first_page for record in bench.records(document_id)] == [2, 3]


def test_what_may_work_later_is_tried_again_beside_an_invoice_that_was_refused(make_bench):
    slow = fails_at_page(2, ModelTimeoutError("stand-in", "timed out"), times=1)
    bench = make_bench(
        lambda asked: ContentFilterError("no") if asked.pages == [1] else slow(asked),
        ai_requests_at_once=1,
    )
    document_id = bench.process("batch.pdf", invoice_pdf(1, 2))
    assert [record.first_page for record in bench.records(document_id)] == [2]
    [issue] = bench.issues(document_id)
    assert (issue.code, issue.actual) == ("extraction_failed", "1")


class OneAtATime:
    """An account that has to wait after every question of a kind."""

    def __init__(self, task):
        self.task = task
        self.has_to_wait = False

    def __call__(self, asked):
        if asked.task == self.task:
            self.has_to_wait = not self.has_to_wait
            if not self.has_to_wait:
                return ModelRateLimitError("stand-in", "slow down")
        return papers.answer(asked)


@pytest.mark.parametrize(
    ("task", "kind", "attempts"), [("invoice", JobKind.EXTRACT, 4), ("pages", JobKind.SPLIT, 3)]
)
def test_a_job_that_gets_on_is_not_given_up(make_bench, task, kind, attempts):
    bench = make_bench(
        OneAtATime(task), max_attempts=2, retry_delay_seconds=10, ai_requests_at_once=1
    )
    letters = text_pdf(*[[f"Letter {n}"] for n in range(1, 46)])
    content = invoice_pdf(1, 2, 3, 4) if task == "invoice" else letters
    document_id = bench.process("post.pdf", content)
    [job] = bench.jobs(document_id, kind)
    assert (job.status, job.attempt) == (JobStatus.DONE, attempts)
    delays = [delay for of, _, delay in bench.queue.sent if of is kind]
    assert max(delays) <= 10  # the pauses begin from the start as well


def test_reading_pages_goes_on_as_long_as_it_gets_on(make_bench, monkeypatch):
    read, failed = steps._read_page, {1}

    def short_of_memory(source, number, document_id):
        if number not in failed:
            failed.add(number)
            raise MemoryError
        return read(source, number, document_id)

    monkeypatch.setattr(steps, "_read_page", short_of_memory)
    monkeypatch.setattr(steps, "WRITE_EVERY", 0)
    bench = make_bench(max_attempts=2)
    document_id = bench.process("batch.pdf", invoice_pdf(1, 2, 3, 4))
    [job] = bench.jobs(document_id, JobKind.READ)
    assert (job.status, job.attempt) == (JobStatus.DONE, 4)
    assert len(bench.records(document_id)) == 4


@pytest.mark.parametrize(
    ("asks_for", "waits", "says"), [(600, 600, "10 min"), (86_400, 3600, "60 min")]
)
def test_a_job_waits_as_long_as_the_provider_asks_for(make_bench, asks_for, waits, says):
    slow_down = ModelRateLimitError("stand-in", "slow down", retry_after=asks_for)
    bench = make_bench(fails_at_page(1, slow_down, times=1), retry_delay_seconds=1)
    document_id = bench.process("march.pdf", invoice_pdf(3))
    assert len(bench.records(document_id)) == 1
    delays = [delay for kind, _, delay in bench.queue.sent if kind is JobKind.EXTRACT]
    assert waits < delays[1] <= waits + 1
    [warning] = [e for e in bench.events(document_id) if e.level is EventLevel.WARNING]
    assert f"Trying again in {says}." in warning.message


def test_a_key_that_is_refused_ends_the_work_on_the_whole_document(make_bench):
    def answering(asked):
        if asked.task == "invoice":
            return ModelAuthenticationError("stand-in", "who are you?")
        return papers.answer(asked)

    bench = make_bench(answering, invoices_per_job=1)
    document_id = bench.process("batch.pdf", invoice_pdf(1, 2, 3))
    document = bench.document(document_id)
    assert (document.status, document.error_code) == (DocumentStatus.FAILED, "not_authorised")
    assert "DOCINTEL_AI_API_KEY" in document.error_message
    assert len(bench.asked("invoice")) == 1
    assert [job.status for job in bench.jobs(document_id, JobKind.EXTRACT)] == [
        JobStatus.FAILED,
        JobStatus.CANCELLED,
        JobStatus.CANCELLED,
    ]


@pytest.mark.parametrize("seeds", [(1,), (1, 2)])
def test_a_document_waits_for_an_ai_model_to_be_set_up(make_bench, seeds):
    bench = make_bench(answering=None)
    document_id = bench.process("batch.pdf", invoice_pdf(*seeds))
    document = bench.document(document_id)
    assert (document.status, document.error_code) == (DocumentStatus.FAILED, "not_set_up")
    assert "DOCINTEL_AI_MODEL" in document.error_message
    pages = [page.read_at for page in bench.pages(document_id)]

    bench.set_up(papers.answer)
    assert documents.retry_all(bench.runtime) == (1, 0)
    bench.run()
    assert bench.document(document_id).status is DocumentStatus.COMPLETED
    assert len(bench.records(document_id)) == len(seeds)
    assert [page.read_at for page in bench.pages(document_id)] == pages


def test_a_job_whose_worker_died_is_given_to_another(bench):
    document_id = bench.upload("march.pdf", invoice_pdf(3))
    job_id = bench.queue.waiting.popleft()
    with bench.runtime.database.session() as session:
        assert jobs.claim(session, job_id)

    bench.runner.recover()
    assert not bench.queue.waiting  # the worker may still be busy

    age(bench, job_id, heartbeat_at=10)
    bench.runner.recover()
    bench.run()
    assert bench.document(document_id).status is DocumentStatus.COMPLETED


def test_a_document_that_kills_every_worker_is_given_up(make_bench):
    bench = make_bench(max_attempts=2)
    document_id = bench.upload("killer.pdf", invoice_pdf(3))
    for _ in range(2):
        job_id = bench.queue.waiting.popleft()
        with bench.runtime.database.session() as session:
            assert jobs.claim(session, job_id)
        age(bench, job_id, heartbeat_at=10)
        bench.runner.recover()
    document = bench.document(document_id)
    assert document.status is DocumentStatus.FAILED
    assert document.error_code == "worker_lost"
    assert not bench.queue.waiting


def test_a_worker_that_always_dies_at_the_same_point_is_given_up(make_bench, monkeypatch):
    """That it reads the letter before that point every time does not mean that it gets on."""

    class Killed(BaseException):
        pass

    read = extracting._read_group

    def deadly(*given):
        if given[-1] == 2:
            raise Killed
        return read(*given)

    monkeypatch.setattr(extracting, "_read_group", deadly)
    monkeypatch.setattr(extracting, "_leave_only", lambda *_: None)  # there is no time for that
    bench = make_bench(max_attempts=2, ai_requests_at_once=1)
    bill = ["INVOICE", "Invoice number: A-1", "Total: 10.00"]
    letter = ["Dear customer,", "our warehouse moves to Lisbon."]
    known = [Paper(number="A-1", total="10.00")]
    document_id = bench.upload("post.pdf", text_pdf(letter, bill, papers=known))
    for _ in range(2):
        with pytest.raises(Killed):
            bench.run()
        [job] = bench.jobs(document_id, JobKind.EXTRACT)
        age(bench, job.id, heartbeat_at=10)
        bench.runner.recover()
    [job] = bench.jobs(document_id, JobKind.EXTRACT)
    assert (job.status, job.error_code) == (JobStatus.FAILED, "worker_lost")
    assert [asked.pages for asked in bench.asked("invoice")] == [[1]]


def test_a_late_result_from_a_worker_presumed_dead_is_ignored(bench):
    bench.upload("march.pdf", invoice_pdf(3))
    job_id = bench.queue.waiting.popleft()
    with bench.runtime.database.session() as session:
        late = jobs.claim(session, job_id)
    age(bench, job_id, heartbeat_at=10)
    bench.runner.recover()
    with bench.runtime.database.session() as session:
        current = jobs.claim(session, job_id)
    with bench.runtime.database.session() as session, pytest.raises(LeaseLost):
        late.hold(session)
    with bench.runtime.database.session() as session:
        assert current.hold(session)


def test_an_upload_survives_a_queue_that_is_down(bench):
    bench.queue.down = True
    document_id = bench.upload("march.pdf", invoice_pdf(3))
    assert bench.document(document_id).status is DocumentStatus.QUEUED
    bench.queue.down = False
    bench.runner.recover()
    bench.run()
    assert bench.document(document_id).status is DocumentStatus.COMPLETED


def test_jobs_that_the_queue_lost_are_sent_again(bench):
    document_id = bench.upload("march.pdf", invoice_pdf(3))
    job_id = bench.queue.waiting.popleft()
    bench.runner.recover()
    assert not bench.queue.waiting  # a worker may just have taken it and not started yet

    age(bench, job_id, dispatched_at=5, available_at=5)
    bench.runner.recover()
    bench.run()
    assert bench.document(document_id).status is DocumentStatus.COMPLETED


def test_a_long_line_is_no_reason_to_send_everything_twice(bench):
    bench.upload("march.pdf", invoice_pdf(3))
    [job_id] = bench.queue.waiting
    age(bench, job_id, dispatched_at=60 * 24, available_at=60 * 24)
    bench.runner.recover()
    assert list(bench.queue.waiting) == [job_id]


@pytest.mark.parametrize("priority", [0, 9])
def test_a_lost_job_is_noticed_when_later_ones_are_started_before_it(bench, priority):
    for number in range(3):
        bench.upload(f"{number}.pdf", invoice_pdf(number + 1))
    lost, later, _ = bench.queue.waiting
    bench.queue.waiting.remove(lost)
    age(bench, lost, dispatched_at=5, available_at=5)
    with bench.runtime.database.session() as session, session.begin():
        session.execute(update(Job).where(Job.id == lost).values(priority=priority))
    bench.runner.recover()
    assert lost not in bench.queue.waiting  # perhaps it just is not its turn yet

    bench.queue.waiting.remove(later)
    with bench.runtime.database.session() as session:
        jobs.claim(session, later)
    bench.runner.recover()
    overtaken = priority == 0  # urgent ones always go before a large document
    assert (lost in bench.queue.waiting) is overtaken


def test_recovery_goes_on_while_the_queue_is_down(bench):
    bench.upload("march.pdf", invoice_pdf(3))
    job_id = bench.queue.waiting.popleft()
    with bench.runtime.database.session() as session:
        jobs.claim(session, job_id)
    age(bench, job_id, heartbeat_at=10)
    bench.queue.down = True
    bench.runner.recover()
    with bench.runtime.database.session() as session:
        assert session.get(Job, job_id).status is JobStatus.QUEUED


def test_delivering_a_job_twice_changes_nothing(bench):
    document_id = bench.upload("march.pdf", invoice_pdf(3))
    for _ in range(50):
        if not bench.queue.waiting:
            break
        job_id = bench.queue.waiting[0]
        bench.step()
        bench.runner.run(job_id)
    assert len(bench.records(document_id)) == 1
    assert {job.attempt for job in bench.jobs(document_id)} == {1}


def test_a_job_that_stopped_halfway_does_not_repeat_finished_pages(make_bench):
    bench = make_bench(pages_per_job=3)
    document_id = bench.upload("batch.pdf", invoice_pdf(1, 2, 3))
    bench.step()
    job_id = bench.queue.waiting.popleft()
    with bench.runtime.database.session() as session:
        lease = jobs.claim(session, job_id)
    half = jobs.Lease(
        lease.job_id, lease.attempt, lease.document_id, lease.run, lease.kind, {"pages": [1, 2]}
    )
    steps.read(bench.runtime, half)
    assert bench.document(document_id).pages_done == 2
    read_at = [page.read_at for page in bench.pages(document_id)]

    age(bench, job_id, heartbeat_at=10)
    bench.runner.recover()
    bench.run()
    assert bench.document(document_id).status is DocumentStatus.COMPLETED
    assert [page.read_at for page in bench.pages(document_id)][:2] == read_at
    [job] = bench.jobs(document_id, JobKind.READ)
    assert job.attempt == 2


def test_what_a_deleted_document_leaves_behind_is_cleaned_up(bench):
    bench.process("march.pdf", invoice_pdf(3))
    notice = bench.process("notice.pdf", text_pdf(["Our warehouse moves to Lisbon."]))
    documents.delete(bench.runtime, notice)
    with bench.runtime.database.session() as session, session.begin():
        session.execute(update(Meaning).values(created_at=func.now() - timedelta(days=2)))
        before = session.scalars(select(Meaning.id)).all()
    bench.runner.clean_up()
    with bench.runtime.database.session() as session:
        left = set(session.scalars(select(Meaning.id)))
        used = set(session.scalars(select(Chunk.meaning_id).where(Chunk.meaning_id.is_not(None))))
    assert left == used
    assert len(left) == len(before) - 1
