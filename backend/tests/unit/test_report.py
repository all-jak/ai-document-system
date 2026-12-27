"""How the measured numbers get into the report."""

import pytest
from evaluation.layouts import LAYOUTS
from evaluation.report import (
    README,
    REPORT,
    SECTIONS,
    certain,
    duration,
    fill,
    interval,
    measured,
    percent,
    sections,
    table,
)


@pytest.mark.parametrize(
    ("right", "of", "text"),
    [
        (3, 3, "100 %"),
        (2, 3, "66.7 %"),
        (1, 2, "50 %"),
        (0, 3, "0 %"),
        (1999, 2000, "99.9 %"),
        (1, 9000, "0.1 %"),
        (0, 0, "–"),
    ],
)
def test_a_share_is_only_called_all_or_nothing_if_it_is(right, of, text):
    assert percent(right, of) == text


@pytest.mark.parametrize(
    ("right", "of", "low", "high"),
    [
        (81, 263, 0.2553, 0.3662),
        (15, 148, 0.0624, 0.1605),
        (0, 20, 0.0000, 0.1611),
        (1, 29, 0.0061, 0.1718),
    ],
)
def test_the_interval_is_the_one_published_for_these_counts(right, of, low, high):
    assert interval(right, of) == pytest.approx((low, high), abs=0.0001)


def test_no_share_can_be_below_nothing_or_above_everything():
    assert {certain(0, of).split("–")[0] for of in range(1, 200)} == {"0"}
    assert {certain(of, of).split("–")[1] for of in range(1, 200)} == {"100 %"}


@pytest.mark.parametrize(
    ("seconds", "text"),
    [
        (0.0217, "22 ms"),
        (0.3965, "0.40 s"),
        (5.93, "5.9 s"),
        (48.2, "48 s"),
        (203, "3 min 23 s"),
        (240, "4 min"),
    ],
)
def test_a_duration_is_as_exact_as_it_needs_to_be(seconds, text):
    assert duration(seconds) == text


def test_a_table_has_its_numbers_on_the_right():
    assert table(("Group", "Files"), [("Scans", 1234), ("Photos | bad", 5)]) == (
        "| Group | Files |\n|---|---:|\n| Scans | 1,234 |\n| Photos \\| bad | 5 |"
    )


def test_only_what_is_between_the_marks_is_replaced():
    text = "# Report\n\n<!-- begin: times -->\nold\n<!-- end: times -->\n\nMy own words.\n"
    assert fill(text, {"times": "| new |", "unused": "-"}) == (
        "# Report\n\n<!-- begin: times -->\n\n| new |\n\n<!-- end: times -->\n\nMy own words.\n"
    )


def test_a_mark_that_nothing_belongs_to_is_an_error():
    with pytest.raises(KeyError, match="tiems"):
        fill("<!-- begin: tiems -->\n<!-- end: tiems -->\n", {"times": "-"})


def group(title, **more):
    """What is kept about some files, here two of which one was read wrongly."""
    return {
        "title": title,
        "files": 2,
        "pages": 2,
        "failed": 0,
        "pages_lost": 0,
        "invoices": 2,
        "all_right": 1,
        "absent": 0,
        "made_up": 0,
        "fields": {"total": {"correct": 1, "wrong": 1}},
        "lines": {"printed": 4, "returned": 4, "right": 3},
        "seconds": 3.0,
        "called_duplicates": 0,
        **more,
    }


def results(**made):
    long = {name: group(f"Long {name}") for name in ("pdf", "csv")}
    return {"public": {}, "made": made, "volume": long}


def rows(section, results, part=0):
    """The cells of each row of a table, by the first of them."""
    lines = SECTIONS[section](results).split("\n\n")[part].splitlines()
    cells = ([cell.strip() for cell in line.strip("|").split("|")] for line in lines)
    return {name: rest for name, *rest in cells}


def test_a_workbook_has_no_pages():
    seen = results(forms=group("Workbooks", pages=0), scans=group("Scans"))
    assert rows("data", seen)["Workbooks"][:2] == ["2", "–"]
    assert rows("data", seen)["Scans"][:2] == ["2", "2"]
    assert rows("throughput", seen)["Workbooks"][1:4] == ["–", "3.0 s", "–"]
    assert rows("throughput", seen)["Scans"][1:4] == ["2", "3.0 s", "40"]


def test_the_fields_are_listed_for_documents_that_had_to_be_read_by_their_layout():
    seen = results(
        **{"known-digital": group("Known"), "ledgers": group("Ledgers", pages=0, files=1)}
    )
    assert rows("fields", seen)["Field"] == ["Known digital"]
    assert rows("fields", seen)["Total"] == ["50 %"]


def test_each_layout_has_a_row_of_its_own():
    def counted(**layouts):
        return {name: {"invoices": of, "all_right": right} for name, (right, of) in layouts.items()}

    seen = results(
        **{
            "unseen-digital": group("Unseen", layouts=counted(letter=(3, 4), strip=(4, 4))),
            "unseen-photos": group("Photos", layouts=counted(letter=(0, 2))),
            "known-digital": group("Known", layouts=counted(boxed=(2, 2))),
        }
    )
    table = rows("unseen-layouts", seen)
    assert table["Layout"] == ["Digital", "Scanned", "Badly photographed"]
    assert table[LAYOUTS["letter"].title] == ["3 of 4", "–", "0 of 2"]
    assert table[LAYOUTS["strip"].title] == ["4 of 4", "–", "–"]
    assert LAYOUTS["boxed"].title not in table
    assert rows("known-layouts", seen)[LAYOUTS["boxed"].title] == ["2 of 2", "–", "–"]


def test_no_two_layouts_are_called_the_same():
    assert len({layout.title for layout in LAYOUTS.values()}) == len(LAYOUTS)


def everything():
    """A small result of every part."""
    waits = {"count": 9, "half": 0.4, "p95": 0.5, "longest": 0.6}
    compared = {
        "title": "Two files",
        "left": 9,
        "right": 9,
        "seconds": 0.1,
        "pairs": 8,
        "pairs_right": 8,
        "planted": 10,
        "found": 9,
        "false_alarms": 1,
    }
    asked = {"questions": 5, "first_right": 4, "found": 5, "shown": 9, "right": 8}
    looks = {"straight_through": 1, "needless_looks": 0, "caught": 1, "slipped_through": 0}
    long = {"seconds_until_searchable": 4.0, "looks": looks}
    return {
        "public": {
            "public-invoices": group("Invoices", all_right=2),
            "public-layouts": group("Layouts"),
            "public-receipts": group("Receipts"),
        },
        "made": {
            name: group(name, looks=looks)
            for name in ("unseen-digital", "unseen-scanned", "unseen-photos", "ledgers")
        },
        "volume": {
            "pdf": group("Long PDF", **long, pages=1000),
            "csv": group("Long list", **long, pages=0),
            "pdf-against-ledger": compared,
            "csv-against-ledger": compared,
        },
        "search": {
            "kinds": {
                **dict.fromkeys(("number", "supplier", "amount", "goods", "other words"), asked),
                "unrelated": {"questions": 6, "answered": 4, "shown": 9},
            }
        },
        "latency": {
            "files": {
                name: {"title": name, "ready": waits, "searchable": waits}
                for name in ("digital", "scan", "photo", "workbook")
            }
        },
        "comparisons": {"pdf-excel": compared},
        "broken": {"files": [{"right": True}, {"right": False}]},
    }


def test_the_summary_says_how_many_invoices_were_read_without_any_mistake():
    read = rows("summary", everything())
    assert read["What was read"] == ["Invoices", "Fields right", "Everything right"]
    assert read["Published scans of invoices"] == ["2", "50 %", "100 %"]
    assert read["Published pictures of made-up invoices"] == ["2", "50 %", "50 %"]
    assert read["Published photos of till receipts"] == ["2", "50 %", "50 %"]
    kept_aside = "Layouts kept aside until the measurement, digital PDF"
    assert read[kept_aside] == ["2", "50 %", "50 %"]


def test_the_summary_says_what_else_was_measured():
    others = rows("summary", everything(), part=1)
    assert others["Invoices with something wrong that were sent to a person"] == ["100 % of 4"]
    assert others["The same for rows of ledgers"] == ["100 % of 2"]
    assert others["Broken or unrelated files handled as intended"] == ["1 of 2"]
    assert others["Time for a PDF of 1,000 pages"] == ["3.0 s"]
    assert others["Planted differences found, PDF or scan against another file"] == [
        "90 % of 20, 2 false alarms"
    ]
    assert others["Planted differences found, one ledger against another"] == [
        "90 % of 10, 1 false alarm"
    ]
    assert others["Searches with the right invoice first"] == ["20 of 25"]


def test_questions_without_an_answer_are_reported_too():
    said = SECTIONS["search"](everything())
    assert "Another 6 questions" in said
    assert "4 of them got hits, 9 in all" in said


def test_the_times_say_how_many_files_they_come_from():
    times = rows("times", everything())
    assert times["File"] == ["Measured", "Ready: half within", "Longest", "Searchable: half within"]
    assert times["digital"] == ["9", "0.40 s", "0.60 s", "0.40 s"]
    assert times["Long list"] == ["1", "3.0 s", "–", "4.0 s"]


def test_what_a_small_measurement_leaves_out_is_not_in_the_tables():
    some = everything()
    for name in ("pdf", "pdf-against-ledger"):
        del some["volume"][name]
    others = rows("summary", some, part=1)
    assert "Time for a PDF of 1,000 pages" not in others
    assert others["Planted differences found, PDF or scan against another file"] == [
        "90 % of 10, 1 false alarm"
    ]
    assert "Long PDF" not in rows("times", some)
    assert "Long list" in rows("times", some)
    assert SECTIONS["known-layouts"](some) == "*Not part of this measurement.*"


def test_invoices_that_were_overlooked_or_made_up_are_not_kept_quiet():
    seen = results(scans=group("Scans", absent=2, made_up=1))
    assert "2 invoices were not found at all" in SECTIONS["accuracy"](seen)
    assert "1 invoice was reported that does not exist" in SECTIONS["accuracy"](seen)


def test_the_model_that_read_the_invoices_is_named():
    about = {
        "measured": "2027-01-02 10:00",
        "commit": "abc1234",
        "machine": "A desk computer",
        "models": {"some-model": 1200},
        "seconds": 90,
    }
    text = SECTIONS["about"]({"made": {"about": about}, "public": {"about": about}})
    assert "AI model: `some-model` (2,400 invoices). Computer: A desk computer." in text


def test_nothing_is_said_before_anything_was_measured():
    assert set(sections({}).values()) == {"*Not measured yet.*"}


def test_the_report_says_what_was_measured():
    """Whoever measures again has to run ``python -m evaluation.report`` as well."""
    for path in (REPORT, README):
        text = path.read_text(encoding="utf-8")
        assert fill(text, sections(measured())) == text
