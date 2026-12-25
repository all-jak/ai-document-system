"""Dividing a file into its invoices. A single PDF often holds hundreds of them.

The AI model sees the head and the foot of the pages, many at once. That is enough to say where
an invoice starts, and it takes one short question for every twenty pages or so.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence

from docintel.domain.identity import loose_number_key
from docintel.extraction.ai import Assistant, Task, prompt
from docintel.extraction.answers import PagesAnswer, PageStart
from docintel.pipeline.layout import Page

SPLIT = Task("pages", prompt("pages"), PagesAnswer)

_HEAD, _FOOT = 15, 8
"""Lines that are shown of a page."""


def find_starts(
    assistant: Assistant, pages: Sequence[Page], before: Page | None = None
) -> dict[int, bool]:
    """Whether an invoice starts on each of the pages, or goes on from the one ``before``."""
    wanted = [page.number for page in pages]
    has_doubted = False

    def complain(answer: PagesAnswer) -> str | None:
        nonlocal has_doubted
        given = {one.page: one for one in answer.pages}
        missing = [str(number) for number in wanted if number not in given]
        problems = [f"You left out page{'s' * (len(missing) > 1)} {', '.join(missing)}."]
        if not missing:
            # If the model stays with it, it is taken as it is.
            problems = [] if has_doubted else [*_two_in_one(given[number] for number in wanted)]
            has_doubted = True
        if not problems:
            return None
        return " ".join([*problems, "Give the whole answer again, for every page."])

    text = "The pages to divide:\n" + "\n".join(map(_excerpt, pages))
    if before:
        text = f"The page before:\n{_excerpt(before)}\n\n{text}"
    answer = assistant.ask(SPLIT, text, check=complain)
    starts = {one.page: one.starts for one in answer.pages}
    return {number: starts[number] or (before is None and number == wanted[0]) for number in wanted}


def _two_in_one(pages: Iterable[PageStart]) -> Iterator[str]:
    """Where a document goes on with another number than it had before."""
    known: str | None = None
    for page in pages:
        if page.starts:
            known = None
        key = loose_number_key(page.number)
        if key and known and key != loose_number_key(known):
            yield (
                f"Page {page.page} has the number “{page.number}”, but you say that it goes on "
                f"with “{known}”. If they are two documents, one starts on page {page.page}."
            )
        known = page.number if key else known


def _excerpt(page: Page) -> str:
    lines = [row.text for row in page.rows()]
    if len(lines) > _HEAD + _FOOT + 1:
        lines = [*lines[:_HEAD], "…", *lines[-_FOOT:]]
    return "\n".join([f'<page number="{page.number}">', *lines, "</page>"])
