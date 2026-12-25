from decimal import Decimal

import pytest

from docintel.db.models import Record
from docintel.domain.invoice import LINE_COLUMNS, Evidence, FieldStatus, LineItem
from docintel.services.records import place, to_invoice, write
from tests.unit.builders import invoice


@pytest.mark.parametrize(
    ("where", "words"),
    [
        ({"first_page": 3}, "page 3"),
        ({"first_page": 3, "row": 409}, "row 409"),
        ({"first_page": 3, "sheet": "May", "row": 12}, "sheet May, row 12"),
        ({"first_page": 3, "sheet": "Invoice"}, "sheet Invoice"),
    ],
)
def test_a_place_is_named_as_people_know_it(where, words):
    assert place(Record(**where)) == words


def test_everything_about_a_line_is_stored():
    numbers = {name: Decimal(n) for n, name in enumerate(LINE_COLUMNS) if name != "description"}
    item = LineItem(
        description="Paper",
        **numbers,
        evidence=Evidence(page=2, quote="Paper 1 2"),
        status={"tax": FieldStatus.UNCERTAIN},
    )
    record = Record()
    write(record, invoice(line_items=[item]))
    assert to_invoice(record).line_items == [item]
