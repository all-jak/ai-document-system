from datetime import date

import pytest

from docintel.domain.dates import date_order, is_printed, order_in, parse_date


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2021-05-29", date(2021, 5, 29)),
        ("2021/05/29", date(2021, 5, 29)),
        ("05/29/2021", date(2021, 5, 29)),
        ("29/05/2021", date(2021, 5, 29)),
        ("29.05.2021", date(2021, 5, 29)),
        ("29 May 2021", date(2021, 5, 29)),
        ("May 29, 2021", date(2021, 5, 29)),
        ("May 29th, 2021", date(2021, 5, 29)),
        ("May 29. 2021", date(2021, 5, 29)),
        ("29-May-21", date(2021, 5, 29)),
        ("29. Mai 2021", date(2021, 5, 29)),
        ("3 août 2024", date(2024, 8, 3)),
        ("29 de mayo de 2021", date(2021, 5, 29)),
        ("Saturday, 29 May 2021", date(2021, 5, 29)),
    ],
)
def test_reads_unambiguous_dates(text, expected):
    parsed = parse_date(text)
    assert parsed is not None
    assert parsed.value == expected
    assert parsed.alternative is None


def test_reports_both_readings_when_day_and_month_could_be_swapped():
    parsed = parse_date("03/04/2026")
    assert {parsed.value, parsed.alternative} == {date(2026, 4, 3), date(2026, 3, 4)}


def test_a_known_order_settles_the_ambiguity():
    assert parse_date("03/04/2026", order="dmy").value == date(2026, 4, 3)
    assert parse_date("03/04/2026", order="mdy").value == date(2026, 3, 4)
    assert parse_date("03/04/2026", order="mdy").alternative is None


def test_same_day_and_month_is_not_ambiguous():
    parsed = parse_date("04/04/2026")
    assert parsed.value == date(2026, 4, 4)
    assert parsed.alternative is None


def test_dotted_dates_are_day_first():
    parsed = parse_date("03.04.2026")
    assert parsed.value == date(2026, 4, 3)
    assert parsed.alternative is None


@pytest.mark.parametrize(
    "text", ["", "soon", "32/01/2024", "2024-13-01", "30 February 2024", "1,234.56", "12345678"]
)
def test_returns_nothing_for_text_that_is_not_a_real_date(text):
    assert parse_date(text) is None


@pytest.mark.parametrize(
    ("texts", "expected"),
    [
        (["03/04/2026", "05/29/2021"], "mdy"),
        (["03/04/2026", "29/05/2021"], "dmy"),
        (["03/04/2026"], None),
        (["05/29/2021", "29/05/2021"], None),
    ],
)
def test_learns_the_order_from_other_dates_in_the_document(texts, expected):
    assert date_order(texts) == expected


@pytest.mark.parametrize(
    "text",
    [
        "12 maja 2026",
        "2026年5月12日",
        "12.5.26",
        "26/05/12",
        "05/12/2026 14:05",
        "Tuesday, 12th of May 2026",
        "12 mai 2026",
    ],
)
def test_a_day_is_printed_if_its_numbers_are(text):
    assert is_printed(date(2026, 5, 12), text)


@pytest.mark.parametrize(
    "text",
    [
        "12 May",  # which year?
        "May 2026",  # which day?
        "12 2026",  # which month?
        "13/05/2026",
        "12/06/2026",
        "令和8年5月12日",
        "due in 12 days",
        "05/05/2026",
    ],
)
def test_a_day_is_not_printed_if_one_of_its_numbers_is_missing(text):
    assert not is_printed(date(2026, 5, 12), text)


def test_every_number_is_used_once():
    assert is_printed(date(2026, 5, 5), "05/05/2026")
    assert not is_printed(date(2026, 5, 5), "05/2026 x")


@pytest.mark.parametrize(
    ("country", "order"),
    [("US", "mdy"), ("PR", "mdy"), ("GB", "dmy"), ("IN", "dmy"), (" us ", "mdy")],
)
def test_the_country_says_whether_day_or_month_comes_first(country, order):
    assert order_in(country) == order


@pytest.mark.parametrize("country", ["CA", "USA", "", "??", None])
def test_nothing_is_said_about_a_country_with_both_habits_or_none_at_all(country):
    assert order_in(country) is None
