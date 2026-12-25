"""Two files about the same invoices that disagree in known places.

Two of every five invoices are changed or left out on the second side, a few more are added,
and everything there stands in another order. What a comparison reports is then held against
the list of what was done. Invoices without a number, a date or a total stay as they are: if
they were changed as well, nobody could tell any more which two belong together. So do those
without a subtotal, because nothing can differ from an amount that isn't printed.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import timedelta
from decimal import Decimal
from itertools import cycle
from typing import Any

from evaluation.invoices import InvoiceSpec, Item

MISSING = "missing"
type Finding = tuple[int | None, int | None, str]
"""An invoice on the left, one on the right, both counted from 0, and the field that differs."""
type Change = Callable[[InvoiceSpec, InvoiceSpec], InvoiceSpec]

_STATED = (
    "invoice_number",
    "invoice_date",
    "supplier_name",
    "customer_name",
    "currency",
    "tax",
    "total",
)


@dataclass(frozen=True)
class Planted:
    right: list[InvoiceSpec]
    links: dict[int, int]
    """Which invoice on the right belongs to which one on the left."""
    findings: frozenset[Finding]


def _plus(value: Decimal | None, more: str) -> Decimal:
    return (value or Decimal(0)) + Decimal(more)


def _other_line(spec: InvoiceSpec) -> InvoiceSpec:
    """A price that was changed in one of two versions of an invoice, all the way down."""
    first, *rest = spec.items
    dearer = Item(
        first.description,
        first.quantity,
        first.unit_price + 1,
        first.amount + first.quantity,
    )
    return replace(
        spec,
        items=(dearer, *rest),
        subtotal=(spec.subtotal or 0) + first.quantity,
        total=(spec.total or 0) + first.quantity,
    )


def _next_number(number: str | None) -> str:
    text = number or "0"
    return f"{text[:-1]}{(int(text[-1]) + 1) % 10}"


_CHANGES: tuple[Change, ...] = (
    lambda spec, _: replace(spec, total=_plus(spec.total, "90.00")),
    lambda spec, _: replace(spec, number=_next_number(spec.number)),
    lambda spec, _: replace(
        spec, subtotal=_plus(spec.subtotal, "-0.50"), total=_plus(spec.total, "-0.50")
    ),
    lambda spec, _: replace(spec, issued=spec.issued and spec.issued + timedelta(days=9)),
    lambda spec, _: replace(spec, tax=_plus(spec.tax, "5.00"), total=_plus(spec.total, "5.00")),
    lambda spec, other: replace(spec, supplier=other.supplier),
)


def plant(
    specs: Sequence[InvoiceSpec], extra: Iterable[InvoiceSpec], *, seed: int, lines: bool = False
) -> Planted:
    """Make the second side. ``lines`` says that it prints line items as well."""

    def can_change(spec: InvoiceSpec) -> bool:
        return None not in (spec.number, spec.issued, spec.subtotal, spec.total)

    changes = cycle(
        (*_CHANGES, *([lambda spec, _: _other_line(spec)] if lines else []), None),
    )
    right: list[InvoiceSpec] = []
    links: dict[int, int] = {}
    findings: set[Finding] = set()
    for index, spec in enumerate(specs):
        changed = spec
        if index % 5 in (1, 3) and can_change(spec):
            change = next(changes)
            if change is None:
                findings.add((index, None, MISSING))
                continue
            changed = change(spec, specs[(index + 1) % len(specs)])
        links[index] = len(right)
        findings |= {(index, len(right), name) for name in _differing(spec, changed)}
        right.append(changed)
    for spec in extra:
        findings.add((None, len(right), MISSING))
        right.append(spec)

    order = random.Random(seed).sample(range(len(right)), len(right))
    now = {before: after for after, before in enumerate(order)}
    return Planted(
        right=[right[before] for before in order],
        links={left: now[place] for left, place in links.items()},
        findings=frozenset(
            (left, None if place is None else now[place], name) for left, place, name in findings
        ),
    )


def _differing(one: InvoiceSpec, other: InvoiceSpec) -> set[str]:
    """The fields that both state, and state differently."""

    def differ(before: Any, after: Any) -> bool:
        return None not in (before, after) and before != after

    here, there = one.label(), other.label()
    names = {name for name in _STATED if differ(here[name], there[name])}
    if differ(one.net, other.net):
        names.add("subtotal")
    if one.items != other.items:
        names.add("line_items")
    return names


type Place = Callable[[dict[str, Any]], int]


def reported(
    pairs: Iterable[dict[str, Any]], place_left: Place, place_right: Place
) -> tuple[dict[int, int], set[Finding]]:
    """The answer of the API in the words of :class:`Planted`."""
    links: dict[int, int] = {}
    findings: set[Finding] = set()
    for pair in pairs:
        left = place_left(pair["left"]) if pair["left"] else None
        right = place_right(pair["right"]) if pair["right"] else None
        if left is None or right is None:
            findings.add((left, right, MISSING))
            continue
        links[left] = right
        for difference in pair["differences"]:
            name = difference["field"].partition(".")[0]
            findings.add((left, right, "subtotal" if name == "net_amount" else name))
    return links, findings


def score(
    links: dict[int, int],
    findings: Iterable[Finding],
    found_links: dict[int, int],
    found: Iterable[Finding],
) -> dict[str, int]:
    planted, seen = set(findings), set(found)
    return {
        "pairs": len(links),
        "pairs_right": len(links.items() & found_links.items()),
        "planted": len(planted),
        "found": len(planted & seen),
        "false_alarms": len(seen - planted),
    }
