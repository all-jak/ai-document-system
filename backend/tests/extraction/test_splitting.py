"""Dividing a file into its invoices: the AI model says on which pages one starts."""

import pytest

from docintel.extraction.errors import AiError
from docintel.extraction.splitting import SPLIT, find_starts
from tests.support.ai import *  # noqa: F403
from tests.support.ai import StandIn
from tests.unit.drawing import draw


def answer(*pages: tuple[int, bool] | tuple[int, bool, str]) -> dict:
    """Whether an invoice starts on each of these pages, and which number is printed there."""
    names = ("page", "starts", "number")
    return {"pages": [dict(zip(names, (*page, None), strict=False)) for page in pages]}


@pytest.fixture
def split(make_assistant):
    """Where invoices start if the model gives these answers, the last one for good."""

    def splitting(pages, *answers, before=None):
        given = list(answers)
        model = StandIn(lambda _: given.pop(0) if len(given) > 1 else given[0])
        return find_starts(make_assistant(model), pages, before), model.asked

    return splitting


PAGES = [draw(f"INV-{number}\nTotal 9.00", number=number) for number in (4, 5, 7)]


def test_every_page_starts_an_invoice_or_goes_on_with_one(split):
    before = draw("INV-3", number=3)
    starts, asked = split(PAGES, answer((4, False), (5, True), (7, False)), before=before)

    assert starts == {4: False, 5: True, 7: False}
    [question] = asked
    assert question.instructions == SPLIT.instructions
    assert question.text == (
        'The page before:\n<page number="3">\nINV-3\n</page>\n\n'
        "The pages to divide:\n"
        '<page number="4">\nINV-4\nTotal 9.00\n</page>\n'
        '<page number="5">\nINV-5\nTotal 9.00\n</page>\n'
        '<page number="7">\nINV-7\nTotal 9.00\n</page>'
    )


def test_the_first_page_of_a_file_starts_its_first_invoice(split):
    starts, [question] = split(PAGES, answer((4, False), (5, False), (7, True)))

    assert starts == {4: True, 5: False, 7: True}
    assert "The page before" not in question.text


def test_a_long_page_is_shown_by_its_head_and_its_foot(split):
    page = draw("\n".join(f"Item {row}" for row in range(1, 61)))
    _, [question] = split([page], answer((1, True)))

    lines = question.text.splitlines()
    assert lines[1:4] == ['<page number="1">', "Item 1", "Item 2"]
    assert lines[16:19] == ["Item 15", "…", "Item 53"]
    assert lines[-2:] == ["Item 60", "</page>"]


def test_a_page_the_model_forgot_is_asked_for_again(split):
    first = answer((4, True), (5, True), (8, True))
    starts, asked = split(PAGES, first, answer((4, True), (5, True), (7, False)))

    assert starts == {4: True, 5: True, 7: False}
    assert asked[1].complaint == "You left out page 7. Give the whole answer again, for every page."


TWO_IN_ONE = {
    "side by side": ((4, True, "INV-4"), (5, False, "INV-5"), (7, True, "INV-7")),
    "with a page between them": ((4, True, "INV-4"), (5, False), (7, False, "INV-7")),
}


@pytest.mark.parametrize("pages", TWO_IN_ONE.values(), ids=TWO_IN_ONE)
def test_a_page_with_another_number_is_asked_about_once(split, pages):
    right = answer((4, True), (5, True), (7, True))
    starts, asked = split(PAGES, answer(*pages), right)
    assert all(starts.values())
    other = next(page for page, is_new, *number in pages if number and not is_new)
    assert asked[1].complaint == (
        f"Page {other} has the number “INV-{other}”, but you say that it goes on with “INV-4”. If "
        f"they are two documents, one starts on page {other}. Give the whole answer again, for "
        "every page."
    )

    starts, asked = split(PAGES, answer(*pages))
    assert (starts[other], len(asked)) == (False, 2)


def test_the_same_number_may_be_written_in_another_way(split):
    _, asked = split(PAGES, answer((4, True, "INV-4"), (5, False, "Inv. 4"), (7, True, "INV-7")))
    assert len(asked) == 1


def test_an_answer_that_stays_incomplete_is_not_guessed(split):
    with pytest.raises(AiError) as problem:
        split(PAGES, answer((4, True)))
    assert problem.value.code == "unusable"
