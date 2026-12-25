"""How the amounts of an invoice belong together, and what they prove about each other."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from decimal import Decimal
from itertools import chain

from docintel.domain.amounts import unit_of
from docintel.domain.invoice import DocumentType, Extracted, Invoice, LineItem, TaxLine

CHARGES = ("discount", "shipping")

ALREADY_IN_SUBTOTAL = ((), ("discount",), ("shipping",), CHARGES)
"""Some invoices print the subtotal before discount and shipping, others after them."""


# --- A single line -----------------------------------------------------------------


def ways_to_amount(
    item: LineItem, *, reduced_below: bool = False
) -> Iterator[tuple[Decimal, tuple[str, ...]]]:
    """What a line can come to, and which of its columns make the difference.

    Its discount is an amount or a percentage, and its tax is included or not. With
    ``reduced_below``, the discount may also be taken off below the lines, all at once.
    """
    if item.quantity is None or item.unit_price is None:
        return
    product = item.quantity * item.unit_price
    nets: list[tuple[Decimal, tuple[str, ...]]] = []
    if item.discount is not None:
        nets.append((product - abs(item.discount).copy_sign(product), ("discount",)))
    if item.discount_rate is not None:
        nets.append((product * (1 - item.discount_rate / 100), ("discount_rate",)))
    if not nets or reduced_below:
        nets.append((product, ()))
    for net, used in nets:
        yield net, used
        if item.tax_rate:
            yield net * (1 + item.tax_rate / 100), (*used, "tax_rate")
        if item.tax:
            yield net + abs(item.tax).copy_sign(net), (*used, "tax")


def price_of(item: LineItem) -> Decimal | None:
    """Quantity times price less the discount, if they are known. No tax is in it yet."""
    return next((way for way, _ in ways_to_amount(item)), None)


def rounding_of(rate: Decimal) -> Decimal:
    """How far a printed rate may be from the exact one: 8.875 % is printed as 8.9 %.

    Whole percentages are taken for exact.
    """
    unit = unit_of(rate.normalize())
    return unit / 2 if unit < 1 else Decimal(0)


def fits(item: LineItem, unit: Decimal, *, reduced_below: bool = False) -> bool:
    """Whether a line comes to its amount, give or take a ``unit`` and what was rounded."""
    return bool(fitting_ways(item, unit, reduced_below=reduced_below))


def fitting_ways(
    item: LineItem, unit: Decimal, *, reduced_below: bool = False
) -> list[tuple[str, ...]]:
    """The columns that lead from quantity times price to the amount, for every way that does.

    Only the size is compared. Whether the line adds or gives back is a matter of the sums.
    """
    if item.amount is None or item.quantity is None or item.unit_price is None:
        return []
    slack = unit + abs(item.quantity) * unit_of(item.unit_price) / 2
    fitting: list[tuple[str, ...]] = []
    for way, used in ways_to_amount(item, reduced_below=reduced_below):
        rates = (getattr(item, name) for name in used if name.endswith("_rate"))
        rounded = sum((rounding_of(rate) for rate in rates), Decimal(0))
        room = slack + abs(item.quantity * item.unit_price) * rounded / 100
        if abs(abs(way) - abs(item.amount)) <= room:
            fitting.append(used)
    return fitting


# --- All of them -------------------------------------------------------------------


def total_of(amounts: Sequence[Decimal | None]) -> Decimal | None:
    """Their sum, unless one is unknown or there are none."""
    known = [amount for amount in amounts if amount is not None]
    return sum(known, Decimal(0)) if known and len(known) == len(amounts) else None


def line_total(invoice: Invoice) -> Decimal | None:
    """What the line items add up to, unless one of them has no amount."""
    return total_of([item.amount for item in invoice.line_items])


def discount_of(invoice: Invoice) -> Decimal:
    return abs(invoice.discount.value or Decimal(0))


def shipping_of(invoice: Invoice) -> Decimal:
    return invoice.shipping.value or Decimal(0)


def charges_of(invoice: Invoice, names: Iterable[str] = CHARGES) -> Decimal:
    """What discount and shipping, or only one of them, change about a sum."""
    amounts = {"discount": -discount_of(invoice), "shipping": shipping_of(invoice)}
    return sum((amounts[name] for name in names), Decimal(0))


def negated(invoice: Invoice) -> Invoice:
    """The same amounts the other way round."""
    turned = invoice.model_copy(deep=True)
    _turn(turned.subtotal, turned.tax, turned.total, turned.shipping)
    _turn_amounts(turned.line_items, turned.tax_lines)
    return turned


def with_any_signs(invoice: Invoice) -> list[Invoice]:
    """The amounts as they are printed and, of a credit note, also by their size.

    Its title says already that money goes back. So some print a minus everywhere, some only
    in front of the total, and some not at all.
    """
    if invoice.document_type is not DocumentType.CREDIT_NOTE:
        return [invoice]
    turned = invoice.model_copy(deep=True)
    lines = line_total(turned)
    if lines is not None and lines < 0:
        _turn_amounts(turned.line_items)
    base = lines if turned.subtotal.value is None else turned.subtotal.value
    if base is not None and base < 0:
        _turn(turned.shipping)
    if turned.tax.value is not None and turned.tax.value < 0:
        _turn_amounts(turned.tax_lines)
    _turn(*(field for field in (turned.subtotal, turned.tax, turned.total) if _is_minus(field)))
    return [invoice, turned]


def _is_minus(field: Extracted[Decimal]) -> bool:
    return field.value is not None and field.value < 0


def _turn(*fields: Extracted[Decimal]) -> None:
    for field in fields:
        field.value = None if field.value is None else -field.value


def _turn_amounts(*lists: Sequence[LineItem | TaxLine]) -> None:
    for line in chain.from_iterable(lists):
        line.amount = None if line.amount is None else -line.amount


# --- What the sums prove -------------------------------------------------------------


def proven_amounts(invoice: Invoice) -> set[str]:
    """Amounts that fit a sum to the cent. Had one of them been misread, it wouldn't fit.

    Those of line items are named as they are everywhere: ``line_items.2.amount``.
    """
    return max((_proven(reading) for reading in with_any_signs(invoice)), key=len)


def _proven(invoice: Invoice) -> set[str]:
    proven = _added_up(invoice)
    for index, item in enumerate(invoice.line_items):
        columns = _multiplied(item, reduced_below=bool(invoice.discount.value))
        proven |= {f"line_items.{index}.{column}" for column in columns}
    return proven


def _added_up(invoice: Invoice) -> set[str]:
    proven: set[str] = set()
    lines, subtotal, total = line_total(invoice), invoice.subtotal.value, invoice.total.value
    of_lines = {f"line_items.{index}.amount" for index in range(len(invoice.line_items))}
    extras = {
        name: amount
        for name, amount in (
            ("tax", invoice.tax.value),
            ("discount", -discount_of(invoice)),
            ("shipping", shipping_of(invoice)),
        )
        if getattr(invoice, name).value is not None and amount is not None
    }
    if lines is not None and subtotal is not None:
        used = _bridge(lines, subtotal, extras, ALREADY_IN_SUBTOTAL)
        if used is not None:
            proven |= {"subtotal", *of_lines, *used}
    base, parts = (lines, of_lines) if subtotal is None else (subtotal, {"subtotal"})
    if base is not None and total is not None:
        # Prices may include the tax, and the subtotal may include the charges.
        ways = [("tax", *CHARGES), CHARGES, ("tax", "shipping"), ("tax", "discount"), ("tax",)]
        used = _bridge(base, total, extras, ways)
        if used is not None:
            proven |= {"total", *parts, *used}
    return proven


def _multiplied(item: LineItem, *, reduced_below: bool) -> tuple[str, ...]:
    """The columns that make up the amount of a line exactly, if they do."""
    if item.amount is None:
        return ()
    for way, used in ways_to_amount(item, reduced_below=reduced_below):
        if abs(way - item.amount) <= unit_of(item.amount) / 2:
            return ("quantity", "unit_price", "amount", *used)
    return ()


def _bridge(
    start: Decimal, goal: Decimal, extras: Mapping[str, Decimal], ways: Sequence[tuple[str, ...]]
) -> set[str] | None:
    """Which charges lead from one amount to the other, or ``None`` if they don't fit."""
    for way in ways:
        used = {name for name in way if name in extras}
        if start + sum((extras[name] for name in used), Decimal(0)) == goal:
            return used
    return None
