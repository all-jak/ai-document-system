"""Rules that decide whether an invoice can be trusted without a person looking.

The same function runs after extraction, after every manual correction and in
the evaluation. Each issue says what is wrong in words a reviewer can act on.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from itertools import chain

from pydantic import BaseModel

from docintel.domain.currency import minor_unit
from docintel.domain.identity import company_similarity, is_same_name, is_shortened, number_key
from docintel.domain.invoice import (
    LINE_COLUMNS,
    DocumentType,
    Extracted,
    FieldStatus,
    Invoice,
    LineItem,
    Lookalike,
)
from docintel.domain.sums import (
    ALREADY_IN_SUBTOTAL,
    CHARGES,
    charges_of,
    fits,
    line_total,
    price_of,
    with_any_signs,
)
from docintel.domain.taxes import (
    UntaxedRest,
    WrongTax,
    check_tax,
    prices_include_tax,
    stated_tax,
    unsaid_rates,
)

LOW_CONFIDENCE = 0.6
SAME_COMPANY = 0.85
UNUSUAL_TAX_SHARE = Decimal("0.35")
OLD_AFTER = timedelta(days=3652)
_MOST_REASONS = 5

LABELS = {
    "invoice_number": "invoice number",
    "invoice_date": "invoice date",
    "supplier_name": "supplier name",
    "customer_name": "customer name",
    "currency": "currency",
    "subtotal": "subtotal",
    "tax": "tax",
    "total": "total",
    "discount": "discount",
    "shipping": "shipping charge",
}
_ESSENTIAL = {
    DocumentType.INVOICE: ("invoice_number", "invoice_date", "supplier_name", "total"),
    DocumentType.CREDIT_NOTE: ("invoice_number", "invoice_date", "supplier_name", "total"),
    DocumentType.RECEIPT: ("total",),
    DocumentType.LEDGER_ENTRY: ("invoice_number", "total"),
}
_EXPECTED = {
    DocumentType.INVOICE: ("customer_name", "currency"),
    DocumentType.CREDIT_NOTE: ("customer_name", "currency"),
    DocumentType.RECEIPT: ("invoice_date", "supplier_name"),
    DocumentType.LEDGER_ENTRY: ("invoice_date",),
}


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class Issue(BaseModel):
    code: str
    severity: Severity
    field: str | None = None
    message: str
    expected: str | None = None
    actual: str | None = None
    related_record_id: str | None = None


@dataclass(frozen=True)
class KnownInvoice:
    """An invoice already in the system, as far as duplicate checks care."""

    record_id: str
    label: str
    invoice_number: str | None
    supplier_name: str | None
    invoice_date: date | None
    total: Decimal | None


def needs_review(issues: Iterable[Issue]) -> bool:
    return any(issue.severity is not Severity.INFO for issue in issues)


def plain_amount(value: Decimal) -> str:
    """Two decimals, or more if they say something. Never scientific notation."""
    exponent = value.normalize().as_tuple().exponent
    places = max(2, -exponent if isinstance(exponent, int) else 2)
    return f"{value:.{places}f}"


def _money(value: Decimal) -> str:
    text = plain_amount(value)
    return f"{value:,.{len(text.partition('.')[2])}f}"


def _rounded(value: Decimal, invoice: Invoice) -> Decimal:
    return value.quantize(min(Decimal("0.01"), minor_unit(invoice.currency.value)))


def _quantity(value: Decimal) -> str:
    return f"{value.normalize():f}"


def validate(invoice: Invoice, known: Sequence[KnownInvoice] = (), *, today: date) -> list[Issue]:
    """Return every problem found, most serious first."""
    issues = [
        *_check_kind(invoice),
        *_check_fields(invoice),
        *_check_line_items(invoice),
        *_check_sums(invoice),
        *_check_other_totals(invoice),
        *_check_tax(invoice),
        *_check_plausibility(invoice, today),
        *_check_duplicates(invoice, known),
    ]
    order = list(Severity)
    return sorted(issues, key=lambda issue: order.index(issue.severity))


_LOOKS_LIKE = {
    Lookalike.PRO_FORMA: "This looks like a pro forma invoice. The final one usually follows.",
    Lookalike.QUOTATION: "This looks like a quotation, not an invoice.",
    Lookalike.ORDER: "This looks like an order, not an invoice.",
    Lookalike.ORDER_CONFIRMATION: "This looks like an order confirmation, not an invoice.",
    Lookalike.DELIVERY_NOTE: "This looks like a delivery note, not an invoice.",
    Lookalike.STATEMENT: "This looks like a statement of account, not an invoice.",
    Lookalike.REMINDER: "This looks like a reminder of an earlier invoice.",
    Lookalike.CORRECTION: "This corrects an earlier invoice. Please check whether it replaces it "
    "or gives money back, and choose the type.",
    Lookalike.DRAFT: "This is marked as a draft.",
    Lookalike.CANCELLED: "This is marked as cancelled.",
    Lookalike.OTHER: "This does not look like an invoice.",
}


def _check_kind(invoice: Invoice) -> Iterator[Issue]:
    total = invoice.total.value
    is_clear = invoice.looks_like is Lookalike.CORRECTION and total is not None and total < 0
    if invoice.looks_like and not is_clear:
        yield Issue(
            code="not_an_invoice",
            severity=Severity.WARNING,
            field="document_type",
            message=_LOOKS_LIKE[invoice.looks_like],
            actual=invoice.looks_like,
        )
    if others := [f"“{name}”" for name in invoice.other_documents]:
        if len(others) == 1:
            there_is, was = "is another document", "was"
            what_to_do = "Type it in, or upload it as a file of its own."
        else:
            there_is, was = f"are {len(others)} more documents", "were"
            what_to_do = "Type them in, or upload them as files of their own."
        yield Issue(
            code="other_documents",
            severity=Severity.WARNING,
            message=f"There {there_is} on the page that {was} not read: {listing(others)}. "
            f"{what_to_do}",
        )


def _check_fields(invoice: Invoice) -> Iterator[Issue]:
    kind = invoice.document_type
    for name, label in LABELS.items():
        field: Extracted = getattr(invoice, name)
        severity = _severity_without(name, kind)
        quote = field.evidence.quote if field.evidence else ""
        match field.status:
            case FieldStatus.INVALID:
                kind_of_value = "date" if name == "invoice_date" else "amount"
                yield Issue(
                    code="invalid_value",
                    severity=severity or Severity.WARNING,
                    field=name,
                    message=f"The {label} is printed as “{quote}”, "
                    f"which is not a readable {kind_of_value}.",
                    actual=quote,
                )
            case FieldStatus.REJECTED:
                yield Issue(
                    code="ungrounded_value",
                    severity=severity or Severity.WARNING,
                    field=name,
                    message=f"“{field.note}” was suggested as the {label}, but it does not "
                    "appear in the document, so it was left blank.",
                    actual=field.note,
                )
            case FieldStatus.UNCERTAIN:
                yield Issue(
                    code="uncertain_value",
                    severity=Severity.WARNING,
                    field=name,
                    message=field.note or f"The {label} was hard to read. Please check it.",
                    actual=quote or None,
                )
            case FieldStatus.FOUND if field.confidence < LOW_CONFIDENCE:
                yield Issue(
                    code="low_confidence",
                    severity=Severity.WARNING,
                    field=name,
                    message=f"The {label} may be something else. Please check it.",
                    actual=quote or None,
                )
            case FieldStatus.MISSING if name == "tax" and _is_tax_overlooked(invoice):
                yield _missing(name, Severity.WARNING, ", although the line items have one")
            case FieldStatus.MISSING if _has_no_place(field, name, kind):
                pass
            case FieldStatus.MISSING if severity:
                yield _missing(name, severity)
            case FieldStatus.MISSING if name in ("subtotal", "tax") and kind in (
                DocumentType.INVOICE,
                DocumentType.CREDIT_NOTE,
            ):
                explained = any(map(_is_total_explained, with_any_signs(invoice)))
                yield _missing(name, Severity.INFO if explained else Severity.WARNING)
    if not invoice.line_items and kind in (DocumentType.INVOICE, DocumentType.CREDIT_NOTE):
        yield Issue(
            code="missing_field",
            severity=Severity.WARNING,
            field="line_items",
            message="No line items were found, so the subtotal could not be checked against them.",
        )
    yield from _unclear_lines(invoice)


def _severity_without(name: str, kind: DocumentType) -> Severity | None:
    if name in _ESSENTIAL[kind]:
        return Severity.ERROR
    return Severity.WARNING if name in _EXPECTED[kind] else None


def _has_no_place(field: Extracted, name: str, kind: DocumentType) -> bool:
    """Whether a list has no column for a value. If it has one, the empty cell is known."""
    in_list = kind is DocumentType.LEDGER_ENTRY and name != "invoice_number"
    return in_list and field.evidence is None


_UNSETTLED = (FieldStatus.UNCERTAIN, FieldStatus.INVALID, FieldStatus.REJECTED)


def _unclear_lines(invoice: Invoice) -> Iterator[Issue]:
    """One entry for each reason or, on a faint page with hundreds of them, a single one."""
    reasons: dict[str | None, dict[int, str]] = {}
    for index, item in enumerate(invoice.line_items):
        for column in LINE_COLUMNS:
            if item.status.get(column) in _UNSETTLED:
                reasons.setdefault(item.note, {}).setdefault(index, column)
    if len(reasons) > _MOST_REASONS:
        reasons = {None: dict(sorted(chain.from_iterable(map(dict.items, reasons.values()))))}
    for reason, columns in reasons.items():
        first, column = next(iter(columns.items()))
        if reason:
            numbers = listing([str(index + 1) for index in columns])
            message = f"{'Line' if len(columns) == 1 else 'Lines'} {numbers}: {reason}"
        elif len(columns) == 1:
            message = f"Line {first + 1} was hard to read. Please compare it with the page."
        else:
            message = f"{len(columns)} lines were hard to read. Please compare them with the page."
        yield Issue(
            code="uncertain_value",
            severity=Severity.WARNING,
            field=f"line_items.{first}.{column}",
            message=message,
        )


def _missing(name: str, severity: Severity, although: str = "") -> Issue:
    return Issue(
        code="missing_field",
        severity=severity,
        field=name,
        message=f"No {LABELS[name]} was found{although}.",
    )


def _tolerance(invoice: Invoice, parts: int = 2) -> Decimal:
    unit = Decimal(1) if _has_no_cents(invoice) else minor_unit(invoice.currency.value)
    return max(2 * unit, unit * parts / 2 + unit)


def _has_no_cents(invoice: Invoice) -> bool:
    """Receipts in yen or rupiah often name no currency, but they never print decimals."""
    amounts = [invoice.subtotal.value, invoice.tax.value, invoice.total.value]
    printed = [value for value in amounts if value is not None]
    printed += [item.amount for item in invoice.line_items if item.amount is not None]
    return (
        invoice.currency.value is None
        and len(printed) > 1
        and all(value.as_tuple().exponent == 0 for value in printed)
    )


def _is_total_explained(invoice: Invoice) -> bool:
    """Whether what is printed comes to the total, so nothing is lost with what is missing."""
    total = invoice.total.value
    base = invoice.subtotal.value if invoice.subtotal.value is not None else line_total(invoice)
    if total is None or base is None:
        return False
    gap = total - base - charges_of(invoice)
    tolerance = _tolerance(invoice, len(invoice.line_items))
    return min(abs(gap), abs(gap - stated_tax(invoice, gap, tolerance))) <= tolerance


def _is_tax_overlooked(invoice: Invoice) -> bool:
    """Whether the total is no more than the subtotal, although the line items are taxed."""
    subtotal, total = invoice.subtotal.value, invoice.total.value
    if invoice.document_type is DocumentType.RECEIPT or subtotal is None or total is None:
        return False
    gap = total - subtotal - charges_of(invoice)
    tolerance = _tolerance(invoice, len(invoice.line_items))
    return abs(gap) <= tolerance < abs(stated_tax(invoice, gap, tolerance))


def _check_other_totals(invoice: Invoice) -> Iterator[Issue]:
    others = [
        other.evidence
        for other in invoice.other_totals
        if other.evidence and other.value != invoice.total.value
    ]
    if not others:
        return
    cells = listing([str(other.cell) for other in others])
    amounts = listing([other.quote for other in others])
    if len(others) == 1:
        found = f"Cell {cells} states another total"
    else:
        found = f"Cells {cells} state other totals"
    yield Issue(
        code="other_total",
        severity=Severity.WARNING,
        field="total",
        message=f"{found} ({amounts}). Please check which one is right.",
        actual=amounts,
    )


def listing(items: Sequence[str]) -> str:
    """The first three, joined as people do it."""
    shown = [*items[:3], f"{len(items) - 3} more"] if len(items) > 4 else list(items)
    return " and ".join([", ".join(shown[:-1]), shown[-1]]) if len(shown) > 1 else shown[0]


def _check_line_items(invoice: Invoice) -> Iterator[Issue]:
    if invoice.document_type is DocumentType.LEDGER_ENTRY and not any(
        item.amount is not None for item in invoice.line_items
    ):
        return  # the list has no column for them
    unit, reduced_below = minor_unit(invoice.currency.value), bool(invoice.discount.value)
    rates = unsaid_rates(invoice, _tolerance(invoice, len(invoice.line_items)))
    for index, item in enumerate(invoice.line_items):
        if item.amount is None:
            if item.status.get("amount") not in _UNSETTLED:
                yield Issue(
                    code="line_amount_missing",
                    severity=Severity.WARNING,
                    field=f"line_items.{index}.amount",
                    message=f"Line {index + 1} has no amount.",
                )
            continue
        price = price_of(item)
        if price is not None and not any(
            fits(reading, unit, reduced_below=reduced_below) for reading in _taxed(item, rates)
        ):
            expected = _rounded(price, invoice)
            yield Issue(
                code="line_amount_mismatch",
                severity=Severity.ERROR,
                field=f"line_items.{index}.amount",
                message=f"Line {index + 1}: {_multiplication(item)} is {_money(expected)}, "
                f"but the line says {_money(item.amount)}.",
                expected=plain_amount(expected),
                actual=plain_amount(item.amount),
            )


def _taxed(item: LineItem, rates: Iterable[Decimal]) -> Iterator[LineItem]:
    """The line as it is printed and, if it says nothing about a tax, with each of the rates."""
    yield item
    if item.tax is None and item.tax_rate is None:
        yield from (item.model_copy(update={"tax_rate": rate}) for rate in rates)


def _multiplication(item: LineItem) -> str:
    """Such as "2 × 50.00 less 10%"."""
    quantity, price = item.quantity or Decimal(0), item.unit_price or Decimal(0)
    text = f"{_quantity(quantity)} × {_money(price)}"
    if item.discount:
        return f"{text} less {_money(abs(item.discount))}"
    return f"{text} less {_quantity(item.discount_rate)}%" if item.discount_rate else text


def _check_sums(invoice: Invoice) -> Iterator[Issue]:
    """Compare the line items with the subtotal, and the subtotal with the total.

    A subtotal is printed before or after discount and shipping. Both comparisons have to
    take it for the same, or what is charged twice would look right. What leaves the least
    to explain is what the invoice means. That is also true of the signs in a credit note.
    """
    readings = (
        [*_check_line_sum(reading, included), *_check_total(reading, included)]
        for reading in with_any_signs(invoice)
        for included in ALREADY_IN_SUBTOTAL
    )
    yield from min(readings, key=len)


def _check_line_sum(invoice: Invoice, included: tuple[str, ...]) -> Iterator[Issue]:
    subtotal, total = invoice.subtotal.value, invoice.total.value
    lines = line_total(invoice)
    if lines is None:
        return
    everything = lines + charges_of(invoice)
    tolerance = _tolerance(invoice, len(invoice.line_items))
    if subtotal is not None:
        reference, label = subtotal, "subtotal"
        gaps = [lines + charges_of(invoice, included) - subtotal]
        if total is not None:
            gaps.append(everything - total)  # prices that already include tax
    elif total is not None:
        reference, label = total, "total"
        gap = total - everything
        gaps = [gap, gap - stated_tax(invoice, gap, tolerance)]
    else:
        return
    if subtotal is None and _is_tax_without_column(invoice, gaps[0], lines):
        return
    if min(map(abs, gaps)) > tolerance:
        yield Issue(
            code="line_sum_mismatch",
            severity=Severity.ERROR,
            field=label,
            message=f"The line items add up to {_money(lines)}, "
            f"but the {label} says {_money(reference)}.",
            expected=plain_amount(lines),
            actual=plain_amount(reference),
        )


def _check_total(invoice: Invoice, included: tuple[str, ...]) -> Iterator[Issue]:
    subtotal, tax, total = invoice.subtotal.value, invoice.tax.value, invoice.total.value
    if subtotal is None or total is None:
        return
    left = charges_of(invoice, [name for name in CHARGES if name not in included])
    tolerance = _tolerance(invoice, 2 if tax is not None else len(invoice.line_items))
    gap = total - subtotal - left
    expected = subtotal + left + stated_tax(invoice, gap, tolerance)
    if abs(total - expected) <= tolerance:
        return
    may_be_included = (
        tax is None
        or invoice.document_type is DocumentType.RECEIPT
        or prices_include_tax(invoice, tolerance)
    )
    if may_be_included and abs(gap) <= tolerance:
        return
    if _is_tax_without_column(invoice, total - expected, subtotal):
        return
    if tax is None:
        message = (
            f"The subtotal is {_money(subtotal)} and the total is {_money(total)}, "
            "but no tax or other charge explains the difference."
        )
    elif left:
        message = (
            f"Subtotal, tax and other charges come to {_money(expected)}, "
            f"but the total says {_money(total)}."
        )
    else:
        message = f"Subtotal plus tax is {_money(expected)}, but the total says {_money(total)}."
    yield Issue(
        code="total_mismatch",
        severity=Severity.ERROR,
        field="total",
        message=message,
        expected=plain_amount(expected),
        actual=plain_amount(total),
    )


def _is_tax_without_column(invoice: Invoice, gap: Decimal, net: Decimal) -> bool:
    """Lists may have net and gross amounts, but not say what lies between them."""
    is_silent = _has_no_place(invoice.tax, "tax", invoice.document_type) and not (
        invoice.tax_lines or any(item.tax or item.tax_rate for item in invoice.line_items)
    )
    return is_silent and net != 0 and 0 <= gap / net <= UNUSUAL_TAX_SHARE


def _check_tax(invoice: Invoice) -> Iterator[Issue]:
    yield from min(([*_odd_tax(reading)] for reading in with_any_signs(invoice)), key=len)


def _odd_tax(invoice: Invoice) -> Iterator[Issue]:
    subtotal, tax = invoice.subtotal.value, invoice.tax.value
    match check_tax(invoice, _tolerance(invoice, len(invoice.line_items))):
        case WrongTax(expected, actual, rate, base):
            expected = _rounded(expected, invoice)
            if rate is not None and base is not None:
                source = f"{rate.normalize():f}% of {_money(base)} is"
            elif any(item.tax for item in invoice.line_items):
                source = "The taxes of the line items add up to"
            else:
                source = "By the rates of the line items it is"
            yield Issue(
                code="tax_mismatch",
                severity=Severity.ERROR,
                field="tax",
                message=f"{source} {_money(expected)}, but the tax says {_money(actual)}.",
                expected=plain_amount(expected),
                actual=plain_amount(actual),
            )
        case UntaxedRest(base, covered, rates):
            yield Issue(
                code="low_tax",
                severity=Severity.WARNING,
                field="tax",
                message=f"At the printed {'rate' if rates == 1 else 'rates'}, the tax covers only "
                f"{_money(_rounded(covered, invoice))} of {_money(base)}. "
                "Please check whether the rest is free of tax.",
            )
        case _ if subtotal and tax and not 0 <= tax / subtotal <= UNUSUAL_TAX_SHARE:
            yield Issue(
                code="unusual_tax",
                severity=Severity.WARNING,
                field="tax",
                message=f"Tax is {tax / subtotal:.0%} of the subtotal, which is unusual.",
                actual=plain_amount(tax),
            )


def _date_with_short_year(invoice: Invoice) -> str | None:
    """The date as printed, if it could start with the year: 26/05/03 may be in 2026."""
    issued = invoice.invoice_date
    if issued.evidence is None or issued.status is FieldStatus.CORRECTED:
        return None
    return None if re.search(r"\d{4}", issued.evidence.quote) else issued.evidence.quote


def _check_plausibility(invoice: Invoice, today: date) -> Iterator[Issue]:
    customer = invoice.customer_name.value
    is_read = invoice.document_type is not DocumentType.LEDGER_ENTRY
    if is_read and is_same_name(invoice.supplier_name.value, customer):
        yield Issue(
            code="same_company",
            severity=Severity.WARNING,
            field="customer_name",
            message=f"“{customer}” is both the supplier and the customer. "
            "Please check who sent the invoice.",
            actual=customer,
        )

    issued = invoice.invoice_date.value
    if issued and issued > today + timedelta(days=1):
        yield Issue(
            code="future_date",
            severity=Severity.WARNING,
            field="invoice_date",
            message=f"The invoice is dated {issued:%d %B %Y}, which is in the future.",
            actual=issued.isoformat(),
        )
    elif issued and today - issued > OLD_AFTER:
        printed = _date_with_short_year(invoice)
        yield Issue(
            code="old_date",
            severity=Severity.WARNING if printed else Severity.INFO,
            field="invoice_date",
            message=f"“{printed}” was read as {issued:%d %B %Y}. "
            "Please check which part is the year."
            if printed
            else f"The invoice is dated {issued:%d %B %Y}, more than ten years ago.",
            actual=issued.isoformat(),
        )

    total = invoice.total.value
    if total is not None and total < 0 and invoice.document_type is not DocumentType.CREDIT_NOTE:
        yield Issue(
            code="negative_total",
            severity=Severity.WARNING,
            field="total",
            message="The total is negative, but this is not marked as a credit note.",
            actual=plain_amount(total),
        )


def _check_duplicates(invoice: Invoice, known: Sequence[KnownInvoice]) -> Iterator[Issue]:
    """Point at the first copy. However many there are, one is enough to act on."""
    exact = next((other for other in known if _is_same_invoice(invoice, other)), None)
    if exact:
        yield Issue(
            code="duplicate_invoice",
            severity=Severity.ERROR,
            field="invoice_number",
            message=f"{invoice.invoice_number.value} from this supplier was already "
            f"received in {exact.label}.",
            related_record_id=exact.record_id,
        )
        return
    similar = next((other for other in known if _looks_like(invoice, other)), None)
    if similar:
        if _same_number(invoice, similar):
            what = "number, date and total, but the supplier is"
            instead = similar.supplier_name
        else:
            what = "supplier, date and total under the number"
            instead = similar.invoice_number or "(none)"
        yield Issue(
            code="possible_duplicate",
            severity=Severity.WARNING,
            field="invoice_number",
            message=f"{similar.label} has the same {what} {instead}.",
            related_record_id=similar.record_id,
        )


def _same_number(invoice: Invoice, other: KnownInvoice) -> bool:
    key = number_key(invoice.invoice_number.value)
    return key is not None and key == number_key(other.invoice_number)


def _is_same_invoice(invoice: Invoice, other: KnownInvoice) -> bool:
    if not _same_number(invoice, other):
        return False
    names = invoice.supplier_name.value, other.supplier_name
    if company_similarity(*names) >= SAME_COMPANY:
        return True
    # A name that is missing, or shorter on one of the two, may be that of another company.
    same_total = other.total is not None and invoice.total.value == other.total
    same_date = other.invoice_date is not None and invoice.invoice_date.value == other.invoice_date
    return same_total if not all(names) else is_shortened(*names) and (same_total or same_date)


def _looks_like(invoice: Invoice, other: KnownInvoice) -> bool:
    if None in (other.total, other.invoice_date):
        return False
    if (invoice.total.value, invoice.invoice_date.value) != (other.total, other.invoice_date):
        return False
    names = invoice.supplier_name.value, other.supplier_name
    return (
        company_similarity(*names) >= SAME_COMPANY
        or is_shortened(*names)
        or _same_number(invoice, other)
    )
