"""The invoices that the evaluation makes up: their pages have to say what their labels say."""

import io
import re
from decimal import Decimal
from itertools import combinations

import pypdfium2 as pdfium
import pytest
from evaluation.invoices import CENT, InvoiceSpec
from evaluation.layouts import KNOWN, LAYOUTS, UNSEEN
from evaluation.synthetic import make_spec, write_pdf

SEEDS = range(20, 24)
FAULTS = {
    None: None,
    "line": "line_amount_mismatch",
    "sum": "line_sum_mismatch",
    "tax": "tax_mismatch",
    "total": "total_mismatch",
}
"""What is wrong on purpose, and the rule that it breaks."""
AMOUNTS = (
    re.compile(r"\d{1,3}(?:[.,'’]?\d{3})*[.,]\d\d(?!\d)"),
    re.compile(r"\d{1,3}(?: \d{3})+,\d\d(?!\d)"),
    re.compile(r"\d{1,2}(?:,\d\d)+,\d{3}\.\d\d(?!\d)"),
)
"""The first one would only find 234,56 in "1 234,56", and 10,120.48 in "1,10,120.48"."""


def text_of(*specs: InvoiceSpec) -> str:
    target = io.BytesIO()
    write_pdf(specs, target)
    with pdfium.PdfDocument(target.getvalue()) as document:
        pages = [page.get_textpage().get_text_bounded() for page in document]
    return " ".join(" ".join(pages).replace("\u202f", " ").replace("\xa0", " ").split())


def amounts_in(text: str) -> set[Decimal]:
    found = [amount for pattern in AMOUNTS for amount in pattern.findall(text)]
    return {Decimal(re.sub(r"\D", "", amount)) * CENT for amount in found}


def says_when(text: str, spec: InvoiceSpec) -> bool:
    """Whether the date of the invoice is printed: "05.10.2026" or "5.10.2026", but not as a
    part of "15.10.2026"."""
    assert spec.issued is not None
    printed = spec.day(spec.issued).casefold()
    ways = {printed, printed.removeprefix("0"), printed.replace(" 0", " ")}
    return any(re.search(rf"(?<!\d){re.escape(way)}", text) for way in ways)


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("template", LAYOUTS)
def test_everything_that_a_label_says_is_printed(template, fault):
    for seed in SEEDS:
        spec = make_spec(seed, template, fault=fault)
        text = text_of(spec).casefold()
        amounts = amounts_in(text)
        assert spec.number.casefold() in text
        assert says_when(text, spec)
        assert spec.supplier.name.casefold() in text
        assert spec.customer is None or spec.customer.name.casefold() in text
        assert {spec.subtotal, spec.total, *(item.amount for item in spec.items)} <= amounts
        if template != "receipt":
            assert {item.unit_price for item in spec.items} <= amounts
        if LAYOUTS[template].two_taxes:
            assert any(one + other == spec.tax for one, other in combinations(amounts, 2)) or (
                spec.tax / 2 in amounts
            )
        else:
            assert spec.tax is None or spec.tax in amounts
        for word in " ".join(item.description for item in spec.items).split():
            # A till cuts long descriptions off.
            assert word.casefold() in text or template == "receipt"


@pytest.mark.parametrize("name", ["invoice_number", "invoice_date", "customer_name", "total"])
@pytest.mark.parametrize("template", LAYOUTS)
def test_what_a_label_leaves_out_is_not_printed(template, name):
    for seed in SEEDS:
        whole, spec = make_spec(seed, template), make_spec(seed, template, omit=(name,))
        assert spec.label()[name] is None
        text = text_of(spec).casefold()
        if name == "invoice_number":
            assert whole.number.casefold() not in text
        elif name == "invoice_date":
            assert not says_when(text, whole)
        elif name == "customer_name":
            assert whole.customer is None or whole.customer.name.casefold() not in text
        elif whole.total not in (whole.subtotal, *(item.amount for item in whole.items)):
            assert whole.total not in amounts_in(text)


def rules_broken(spec: InvoiceSpec) -> set[str]:
    """What is wrong with the figures, worked out anew."""
    net = spec.subtotal - spec.discount
    tax = spec.tax or Decimal(0)
    return {
        code
        for code, holds in {
            "line_amount_mismatch": all(
                (item.quantity * item.unit_price - item.amount).copy_abs() < CENT
                for item in spec.items
            ),
            "line_sum_mismatch": sum(item.amount for item in spec.items) == spec.subtotal,
            "tax_mismatch": (net * spec.tax_rate / 100 - tax).copy_abs() < CENT,
            "total_mismatch": net + spec.shipping + tax == spec.total,
        }.items()
        if not holds
    }


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("template", LAYOUTS)
def test_a_fault_breaks_one_rule_and_the_label_names_it(template, fault):
    for seed in SEEDS:
        spec = make_spec(seed, template, fault=fault)
        cannot_be = fault is None or (fault == "tax" and spec.tax is None)
        expected = set() if cannot_be else {FAULTS[fault]}
        assert rules_broken(spec) == expected == spec.expected_issues


def test_no_layout_takes_the_place_of_another():
    assert not KNOWN.keys() & UNSEEN.keys()
