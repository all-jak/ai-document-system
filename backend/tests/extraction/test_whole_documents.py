"""From a file to an invoice, with a model that copies everything the way it is printed.

That is the best a model can do. What gets lost then is lost by the code around it.
"""

from decimal import Decimal

import pytest
from evaluation.layouts.own import OWN
from evaluation.synthetic import make_spec

from docintel.domain.invoice import FieldStatus
from docintel.extraction.interpret import interpret
from docintel.extraction.invoices import read_invoice
from docintel.pipeline.files import FileKind
from docintel.pipeline.reader import open_source
from tests.support.ai import *  # noqa: F403
from tests.support.ai import StandIn
from tests.support.files import specs_pdf
from tests.support.papers import answer

AMOUNTS = ("subtotal", "tax", "total")
NAMES = ("invoice_number", "supplier_name", "customer_name", "currency")


def pages_of(tmp_path, content: bytes):
    path = tmp_path / "file.pdf"
    path.write_bytes(content)
    with open_source(path, FileKind.PDF) as source:
        return [source.read(number) for number in range(1, source.page_count + 1)]


@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize("template", OWN)
def test_what_a_model_copies_arrives_as_it_is_printed(make_assistant, tmp_path, template, seed):
    spec = make_spec(seed, template)
    expected = spec.label()
    pages = pages_of(tmp_path, specs_pdf([spec]))

    invoice = interpret(read_invoice(make_assistant(StandIn(answer)), pages), pages)

    assert {name: getattr(invoice, name).value for name in NAMES} == {
        name: expected[name] for name in NAMES
    }
    assert invoice.invoice_date.value == spec.issued
    for name in AMOUNTS:
        value = getattr(invoice, name).value
        assert value == (expected[name] and Decimal(expected[name])), name
    lines = [(item.description, item.quantity, item.amount) for item in invoice.line_items]
    shown = [(item.description, item.quantity, item.amount) for item in spec.items]
    if template == "receipt":  # which has no room for long names
        shown = [
            (name[: len(line[0])], *rest) for (name, *rest), line in zip(shown, lines, strict=True)
        ]
    assert lines == shown
    wrong = {FieldStatus.UNCERTAIN, FieldStatus.INVALID, FieldStatus.REJECTED}
    assert not wrong & {getattr(invoice, name).status for name in (*NAMES, *AMOUNTS)}
