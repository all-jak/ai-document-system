"""Comparing a tax with its rate, wherever that is printed: beside the tax or on every line."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Self

from docintel.domain.amounts import is_rate
from docintel.domain.invoice import FieldStatus, Invoice, LineItem, TaxLine
from docintel.domain.sums import (
    charges_of,
    discount_of,
    line_total,
    negated,
    price_of,
    rounding_of,
    shipping_of,
)

_MANY = 4096
"""So many ways to add up the lines leave nearly every amount explained."""


@dataclass(frozen=True)
class WrongTax:
    expected: Decimal
    actual: Decimal
    rate: Decimal | None = None
    base: Decimal | None = None
    """What the printed rate was applied to. Both are empty if the lines have the rates."""

    def negated(self) -> Self:
        base = None if self.base is None else -self.base
        return replace(self, expected=-self.expected, actual=-self.actual, base=base)


@dataclass(frozen=True)
class UntaxedRest:
    """Less tax than expected may be right: some goods and services are free of it."""

    base: Decimal
    covered: Decimal
    rates: int
    """How many are printed."""

    def negated(self) -> Self:
        return replace(self, base=-self.base, covered=-self.covered)


def check_tax(invoice: Invoice, tolerance: Decimal) -> WrongTax | UntaxedRest | None:
    """What is odd about the tax in view of its rates, if anything is."""
    tax = invoice.tax.value
    if not tax:
        return None
    if tax < 0:
        found = check_tax(negated(invoice), tolerance)
        return found and found.negated()
    if not invoice.line_items or not all(map(_tells_its_tax, invoice.line_items)):
        return _by_printed_rates(invoice, tax, tolerance)
    usual, nearest = _by_lines(invoice, tax, tolerance)
    return None if abs(tax - nearest) <= tolerance else WrongTax(expected=usual, actual=tax)


def prices_include_tax(invoice: Invoice, tolerance: Decimal) -> bool:
    """Whether the tax is only stated, because the subtotal and the lines contain it."""
    taxes = _printed(invoice)
    tax, subtotal = invoice.tax.value, invoice.subtotal.value
    if not tax or subtotal is None:
        return False
    if taxes and all(one.included for one in taxes):
        return True
    gross = subtotal + charges_of(invoice)
    known = [(one.rate, one.amount) for one in taxes if one.rate and one.amount is not None]
    return bool(known) and all(
        _fits(rate, amount, gross - tax, tolerance) and not _fits(rate, amount, gross, tolerance)
        for rate, amount in known
    )


def stated_tax(invoice: Invoice, gap: Decimal, tolerance: Decimal) -> Decimal:
    """The tax or, if its sum isn't printed, what the line items make it.

    They leave open whether discount and shipping are taxed as well. So of what is possible,
    this is what explains most of the ``gap`` between the total and the other amounts.
    """
    if invoice.tax.value is not None:
        return invoice.tax.value
    return _by_lines(invoice, gap, tolerance)[1]


def unsaid_rates(invoice: Invoice, tolerance: Decimal) -> list[Decimal]:
    """The rates of a tax that the amounts of the lines may include without saying so."""
    tax, subtotal, total = invoice.tax.value, invoice.subtotal.value, invoice.total.value
    if tax is None and subtotal is not None and total is not None:
        tax = total - subtotal - charges_of(invoice)
    lines = line_total(invoice)
    if tax and total is not None and lines is not None:
        gap = total - lines - charges_of(invoice)
        if abs(gap - tax) <= tolerance < abs(tax):
            return []  # it is added to them below
    printed = [one.rate for one in _printed(invoice) if one.rate]
    if printed:
        return printed
    if not tax:
        return []
    bases = {subtotal, None if total is None else total - tax}
    return [tax * 100 / base for base in bases if base and is_rate(tax * 100 / base)]


# --- By the line items ---------------------------------------------------------------


type _Taxes = tuple[Decimal, Decimal]
"""That of the goods alone and, of all that are possible, the nearest to what is looked for."""


def _by_lines(invoice: Invoice, goal: Decimal, tolerance: Decimal) -> _Taxes:
    """What the lines make the tax. If the sums allow it, their amounts may include it."""
    without = _taxes(invoice, goal, included=False)
    lines, total = line_total(invoice), invoice.total.value
    if lines is None or total is None or abs(lines + charges_of(invoice) - total) > tolerance:
        return without
    included = _taxes(invoice, goal, included=True)
    return min(without, included, key=lambda taxes: abs(taxes[1] - goal))


def _taxes(invoice: Invoice, goal: Decimal, *, included: bool) -> _Taxes:
    """Discount and shipping are taxed as well or not. If there are several rates, they may
    also be split between them."""
    taxed = [_taxed(item, included=included) for item in invoice.line_items]
    if not any(share for _, share in taxed):
        taxed = _taxed_below(invoice, included=included)
    goods = sum((base * share for base, share in taxed), Decimal(0))
    shares = {share for base, share in taxed if base}
    highest = max(shares, default=Decimal(0))
    less, more = discount_of(invoice) * highest, shipping_of(invoice) * highest
    ways = (goods, goods - less, goods + more, goods - less + more)
    if len(shares) > 1:
        return goods, min(max(goal, min(ways)), max(ways))
    return goods, min(ways, key=lambda way: abs(way - goal))


def _taxed(item: LineItem, *, included: bool) -> tuple[Decimal, Decimal]:
    """What is taxed about a line, and how much of that the tax makes up."""
    base = _base(item) or Decimal(0)
    if item.tax is not None:
        return base, abs(item.tax / base) if base else Decimal(0)
    rate = item.tax_rate or Decimal(0)
    return base, _share(rate, included=included and item.amount is not None)


def _taxed_below(invoice: Invoice, *, included: bool) -> list[tuple[Decimal, Decimal]]:
    """The same for a rate that is printed below the lines, or in a list, without its tax."""
    rates = [one.rate for one in invoice.tax_lines if one.rate and one.amount is None]
    base = line_total(invoice) if invoice.subtotal.value is None else invoice.subtotal.value
    if not rates or base is None:
        return []
    return [(base, _share(sum(rates, Decimal(0)), included=included))]


def _share(rate: Decimal, *, included: bool) -> Decimal:
    """Which part of an amount its tax is."""
    return rate / (100 + rate if included else 100)


def _base(item: LineItem) -> Decimal | None:
    return price_of(item) if item.amount is None else item.amount


def _tells_its_tax(item: LineItem) -> bool:
    return _base(item) is not None and (item.tax is not None or item.tax_rate is not None)


# --- By the rates beside the taxes -------------------------------------------------


def _by_printed_rates(
    invoice: Invoice, tax: Decimal, tolerance: Decimal
) -> WrongTax | UntaxedRest | None:
    taxes = _printed(invoice)
    known = [(one.rate, one.amount) for one in taxes if one.rate is not None and one.amount]
    bases = _bases(invoice, tax)
    if not known or not bases:
        return None
    usual = bases[0]
    for rate, amount in known:
        if all(amount > _part(rate, base) + _slack(rate, base, tolerance) for base in bases):
            return WrongTax(_part(rate, usual), amount, rate, usual)
    if len(known) < len(taxes) or any(
        _fits(rate, amount, base, tolerance) for rate, amount in known for base in bases
    ):
        return None  # one tax that applies to everything is enough
    covered = sum((amount * 100 / rate for rate, amount in known if rate), Decimal(0))
    unclear = sum((tolerance * 100 / rate for rate, _ in known if rate), Decimal(0))
    others = [item.amount for item in invoice.line_items if item.amount]
    others += [shipping_of(invoice), -discount_of(invoice)]
    rests = [base - covered for base in bases]
    if len(known) == 1:  # while several taxes may be on the same goods
        rests = [rest for rest in rests if rest >= -unclear]
    if any(rest <= unclear or _some_add_up(others, rest, unclear) for rest in rests):
        return None
    return UntaxedRest(covered + rests[0], covered, len(known))


def _printed(invoice: Invoice) -> list[TaxLine]:
    """The taxes with their rates. After a correction, only a single one is still known."""
    taxes = invoice.tax_lines
    if invoice.tax.status is not FieldStatus.CORRECTED:
        return taxes
    if len(taxes) != 1:
        return []
    return [taxes[0].model_copy(update={"amount": invoice.tax.value})]


def _bases(invoice: Invoice, tax: Decimal) -> list[Decimal]:
    """The amounts that the tax may have been calculated from, the most likely one first."""
    subtotal, total = invoice.subtotal.value, invoice.total.value
    start = line_total(invoice) if subtotal is None else subtotal
    discount, shipping = discount_of(invoice), shipping_of(invoice)
    bases = []
    if start is not None:
        less = start - discount
        bases = [start, start + shipping, less, less + shipping]
    if total is not None:
        net = total - tax
        is_likely = subtotal is None or net in bases
        bases.insert(0 if is_likely else len(bases), net)
    return bases


def _part(rate: Decimal, base: Decimal) -> Decimal:
    return base * rate / 100


def _slack(rate: Decimal, base: Decimal, tolerance: Decimal) -> Decimal:
    """What rounding explains: that of the amounts, and that of the rate."""
    return tolerance + _part(rounding_of(rate), abs(base))


def _fits(rate: Decimal, amount: Decimal, base: Decimal, tolerance: Decimal) -> bool:
    return abs(amount - _part(rate, base)) <= _slack(rate, base, tolerance)


def _some_add_up(amounts: Iterable[Decimal], goal: Decimal, tolerance: Decimal) -> bool:
    """Whether some of the amounts come to the goal together."""
    sums = {Decimal(0)}
    for amount in amounts:
        sums |= {known + amount for known in sums}
        if len(sums) > _MANY:
            return True
    return any(abs(one - goal) <= tolerance for one in sums)
