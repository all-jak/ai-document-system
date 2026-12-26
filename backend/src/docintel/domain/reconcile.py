"""Cross-verification: do two sets of documents describe the same invoices?

Used for PDF against PDF and PDF against Excel alike. Entries are paired by the
strongest evidence first, one to one, and each pair is then compared field by
field. A field that one side does not have is listed as not compared rather than
reported as a difference, but without any amount to compare nothing counts as equal.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict, deque
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from functools import cached_property

from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from docintel.domain.currency import minor_unit
from docintel.domain.identity import (
    company_key,
    company_similarity,
    is_cut_short,
    is_shortened,
    loose_number_key,
    number_key,
    number_parts,
)
from docintel.domain.invoice import LineItem
from docintel.domain.validation import SAME_COMPANY, plain_amount

CONFLICTING_COMPANY = 0.6
SIMILAR_NUMBER = 80
SIMILAR_DESCRIPTION = 70
MOST_COMBINATIONS = 100_000
"""In larger groups, only entries or lines that stand close to each other are compared."""
CLOSE = 25
CENT = Decimal("0.01")
COMPARED_FIELDS = (
    "invoice_number",
    "invoice_date",
    "supplier_name",
    "customer_name",
    "currency",
    "subtotal",
    "tax",
    "total",
)


@dataclass(frozen=True)
class Entry:
    """One invoice on one side of the comparison."""

    id: str
    invoice_number: str | None = None
    invoice_date: date | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    currency: str | None = None
    subtotal: Decimal | None = None
    net: Decimal | None = None
    """The subtotal after discount and shipping, if the invoice prints any."""
    tax: Decimal | None = None
    total: Decimal | None = None
    lacks_total: bool = False
    """It should name a total, but none could be read."""
    line_items: tuple[LineItem, ...] = ()

    @cached_property
    def in_cents(self) -> tuple[Decimal | None, Decimal | None]:
        """Total and subtotal, as exact as it takes to find the partner."""
        unit = max(CENT, minor_unit(self.currency))
        total, subtotal = (
            None if value is None else _rounded(value, unit)
            for value in (self.total, self.subtotal)
        )
        return total, subtotal


class PairStatus(StrEnum):
    MATCHED = "matched"
    MISMATCHED = "mismatched"
    LEFT_ONLY = "left_only"
    RIGHT_ONLY = "right_only"


class Difference(BaseModel):
    field: str
    left: str | None
    right: str | None
    delta: Decimal | None = None
    """Right minus left, for amounts."""
    right_field: str | None = None
    """What it is called on the right side, for a line that stands in another place there."""


class Pair(BaseModel):
    status: PairStatus
    left_id: str | None = None
    right_id: str | None = None
    matched_on: str | None = None
    differences: list[Difference] = Field(default_factory=list)
    not_compared: list[str] = Field(default_factory=list)


class Summary(BaseModel):
    matched: int = 0
    mismatched: int = 0
    left_only: int = 0
    right_only: int = 0
    left_total: dict[str, Decimal] = Field(default_factory=dict)
    right_total: dict[str, Decimal] = Field(default_factory=dict)


class Reconciliation(BaseModel):
    pairs: list[Pair]
    summary: Summary


def as_credit(entry: Entry) -> Entry:
    """The amounts of a credit note count as negative, whether it prints a minus or not."""

    def negative(value: Decimal | None) -> Decimal | None:
        return None if value is None else -abs(value)

    lines = entry.line_items
    if sum(line.amount or 0 for line in lines) > 0:
        lines = tuple(
            line.model_copy(update={"amount": None if line.amount is None else -line.amount})
            for line in lines
        )
    return replace(
        entry,
        subtotal=negative(entry.subtotal),
        net=negative(entry.net),
        tax=negative(entry.tax),
        total=negative(entry.total),
        line_items=lines,
    )


type KeyOf = Callable[[Entry], Hashable | None]
type Accepts = Callable[[Entry, Entry], bool]
type Partners = Mapping[str, tuple[Pair, Entry]]
"""For each entry of one side that was paired, the pair and the entry of the other side."""


def reconcile(left: Sequence[Entry], right: Sequence[Entry]) -> Reconciliation:
    """Pair the entries of both sides and describe every difference."""
    passes: list[tuple[str, KeyOf, Accepts]] = [
        ("invoice number", lambda e: number_key(e.invoice_number), _not_in_conflict),
        ("similar invoice number", lambda e: loose_number_key(e.invoice_number), _not_in_conflict),
        ("similar invoice number", _last_digits, _lacks_its_beginning),
        ("similar invoice number", lambda e: (e.in_cents[0], e.invoice_date), _has_similar_number),
        ("supplier, date and total", _supplier_date_total, _lacks_its_number),
        ("supplier, date and total", _supplier_date_total, _same_supplier),
    ]
    open_left = {entry.id: entry for entry in left}
    open_right = {entry.id: entry for entry in right}
    on_left: dict[str, tuple[Pair, Entry]] = {}
    on_right: dict[str, tuple[Pair, Entry]] = {}
    for reason, key_of, accepts in passes:
        for one, other in _pair_up(open_left.values(), open_right.values(), key_of, accepts):
            pair = _compare(one, other, reason)
            on_left[one.id], on_right[other.id] = (pair, other), (pair, one)
            del open_left[one.id], open_right[other.id]

    ordered = [
        on_left[entry.id][0]
        if entry.id in on_left
        else Pair(status=PairStatus.LEFT_ONLY, left_id=entry.id)
        for entry in left
    ]
    ordered += [
        Pair(status=PairStatus.RIGHT_ONLY, right_id=entry.id)
        for entry in right
        if entry.id in open_right
    ]
    counts = dict.fromkeys(PairStatus, 0)
    for pair in ordered:
        counts[pair.status] += 1
    return Reconciliation(
        pairs=ordered,
        summary=Summary(
            **{status.value: count for status, count in counts.items()},
            left_total=_totals(left, on_left),
            right_total=_totals(right, on_right),
        ),
    )


def _pair_up(
    left: Iterable[Entry], right: Iterable[Entry], key_of: KeyOf, accepts: Accepts
) -> list[tuple[Entry, Entry]]:
    """Best one-to-one pairs among entries that share a key."""
    ours, theirs = _grouped(left, key_of), _grouped(right, key_of)
    chosen: list[tuple[Entry, Entry]] = []
    for key, ones in ours.items():
        others = theirs.get(key, [])
        if len(ones) * len(others) <= MOST_COMBINATIONS:
            chosen += _best_pairs(ones, others, accepts)
        else:
            chosen += _close_pairs(ones, others, accepts)
    return chosen


def _grouped(entries: Iterable[Entry], key_of: KeyOf) -> dict[Hashable, list[Entry]]:
    groups: defaultdict[Hashable, list[Entry]] = defaultdict(list)
    for entry in entries:
        if (key := key_of(entry)) is not None:
            groups[key].append(entry)
    return groups


def _best_pairs(
    ones: Sequence[Entry], others: Sequence[Entry], accepts: Accepts
) -> list[tuple[Entry, Entry]]:
    candidates = [
        (_agreement(one, other), one, other)
        for one in ones
        for other in others
        if accepts(one, other)
    ]
    candidates.sort(key=lambda candidate: candidate[0], reverse=True)
    used: set[tuple[str, str]] = set()
    chosen = []
    for _, one, other in candidates:
        if ("L", one.id) in used or ("R", other.id) in used:
            continue
        used |= {("L", one.id), ("R", other.id)}
        chosen.append((one, other))
    return chosen


def _close_pairs(
    ones: Sequence[Entry], others: Sequence[Entry], accepts: Accepts
) -> list[tuple[Entry, Entry]]:
    """Sorted in the same way, entries that belong together stand close to each other."""
    waiting = sorted(others, key=_similar_first)
    order = [_similar_first(other) for other in waiting]
    chosen = []
    for one in sorted(ones, key=_similar_first):
        middle = bisect_left(order, _similar_first(one))
        close = [
            (_agreement(one, waiting[index]), -abs(index - middle), index)
            for index in range(max(0, middle - CLOSE), min(len(waiting), middle + CLOSE))
            if accepts(one, waiting[index])
        ]
        if close:
            _, _, best = max(close)
            chosen.append((one, waiting.pop(best)))
            order.pop(best)
    return chosen


def _similar_first(entry: Entry) -> tuple[Decimal, str, str, str]:
    return (
        entry.subtotal or Decimal(0),
        entry.currency or "",
        company_key(entry.supplier_name) or "",
        number_key(entry.invoice_number) or "",
    )


def _agreement(left: Entry, right: Entry) -> float:
    ours, theirs = (
        (*entry.in_cents, entry.invoice_date, entry.currency) for entry in (left, right)
    )
    score = sum(
        weight
        for one, other, weight in zip(ours, theirs, (4, 1, 2, 1), strict=True)
        if one is not None and one == other
    )
    return score + company_similarity(left.supplier_name, right.supplier_name)


def _not_in_conflict(left: Entry, right: Entry) -> bool:
    """A shared number is not enough when both supplier and total disagree."""
    same_total = left.in_cents[0] == right.in_cents[0]
    names = left.supplier_name, right.supplier_name
    if not all(names) or same_total:
        return True
    return company_similarity(*names) >= CONFLICTING_COMPANY or is_shortened(*names)


def _same_supplier(left: Entry, right: Entry) -> bool:
    return _is_same_company(left.supplier_name, right.supplier_name)


def _is_same_company(one: str | None, other: str | None) -> bool:
    return company_similarity(one, other) >= SAME_COMPANY or is_shortened(one, other)


def _last_digits(entry: Entry) -> str | None:
    parts = number_parts(entry.invoice_number)
    return next((part for part in reversed(parts) if part.isdigit()), None)


def _lacks_its_beginning(left: Entry, right: Entry) -> bool:
    """What is left of a number is on many invoices, so two of the other values have to agree."""
    ours, theirs = ((entry.in_cents[0], entry.invoice_date) for entry in (left, right))
    agree = [one is not None and one == other for one, other in zip(ours, theirs, strict=True)]
    return (
        is_cut_short(left.invoice_number, right.invoice_number)
        and _not_in_conflict(left, right)
        and sum([_same_supplier(left, right), *agree]) >= 2
    )


def _has_similar_number(left: Entry, right: Entry) -> bool:
    one, other = number_key(left.invoice_number), number_key(right.invoice_number)
    return bool(
        one
        and other
        and fuzz.ratio(one, other) >= SIMILAR_NUMBER
        and _not_in_conflict(left, right)
        and _same_supplier(left, right)
    )


def _supplier_date_total(entry: Entry) -> Hashable | None:
    if entry.total is None or entry.invoice_date is None or not company_key(entry.supplier_name):
        return None
    return (entry.in_cents[0], entry.invoice_date)


def _lacks_its_number(left: Entry, right: Entry) -> bool:
    keys = number_key(left.invoice_number), number_key(right.invoice_number)
    return None in keys and _same_supplier(left, right)


def _compare(left: Entry, right: Entry, reason: str) -> Pair:
    currency = left.currency or right.currency
    differences: list[Difference] = []
    not_compared: list[str] = []
    for name in COMPARED_FIELDS:
        one, other = getattr(left, name), getattr(right, name)
        if one is None or other is None:
            not_compared.append(name)
        elif name == "subtotal":
            if not _same_net(left, right, currency):
                differences.append(_subtotal_difference(left, right))
        elif not _same(name, one, other, currency):
            differences.append(_difference(name, one, other))
    if missing := _missing_amount(left, right):
        differences.append(_difference(missing, getattr(left, missing), getattr(right, missing)))
        not_compared.remove(missing)
    if left.line_items and right.line_items:
        differences += _compare_lines(left.line_items, right.line_items, currency)
    else:
        not_compared.append("line_items")
    return Pair(
        status=PairStatus.MISMATCHED if differences else PairStatus.MATCHED,
        left_id=left.id,
        right_id=right.id,
        matched_on=reason,
        differences=differences,
        not_compared=not_compared,
    )


def _missing_amount(left: Entry, right: Entry) -> str | None:
    """Which amount one side would have to name to be compared, as the same number and date
    don't show that two invoices come to the same."""
    totals = (left.total, right.total)
    nets = (left.subtotal, right.subtotal)
    has_no_totals = totals == (None, None)
    if None not in totals:
        return None
    if None not in nets:
        is_unreadable = left.lacks_total or right.lacks_total
        return "total" if is_unreadable and not has_no_totals else None
    return "subtotal" if has_no_totals and nets != (None, None) else "total"


def _same(name: str, left: object, right: object, currency: str | None) -> bool:
    if name == "invoice_number":
        one, other = str(left), str(right)
        return number_key(one) == number_key(other) or is_cut_short(one, other)
    if name in ("supplier_name", "customer_name"):
        return _is_same_company(str(left), str(right))
    if isinstance(left, Decimal) and isinstance(right, Decimal):
        return _is_as_much(left, right, currency)
    return left == right


def _same_net(left: Entry, right: Entry, currency: str | None) -> bool:
    """An invoice prints the subtotal before discount and shipping, a ledger books the
    net amount after them. Both are right if they meet at either of the two."""
    return any(
        _is_as_much(one, other, currency)
        for one in (left.subtotal, left.net)
        for other in (right.subtotal, right.net)
        if one is not None and other is not None
    )


def _is_as_much(one: Decimal, other: Decimal, currency: str | None = None) -> bool:
    """A formula leaves 17.498 in a cell that shows 17.50. What isn't in a known currency is
    as exact as the rougher of the two numbers, but at least to two decimals."""
    unit = minor_unit(currency) if currency else max(_last_digit(one), _last_digit(other))
    return _rounded(one, unit) == _rounded(other, unit)


def _last_digit(value: Decimal) -> Decimal:
    exponent = value.normalize().as_tuple().exponent
    return CENT.scaleb(exponent + 2) if isinstance(exponent, int) and exponent < -2 else CENT


def _rounded(value: Decimal, unit: Decimal) -> Decimal:
    return value.quantize(unit, ROUND_HALF_UP)


def _subtotal_difference(left: Entry, right: Entry) -> Difference:
    """If only one side knows both amounts, the other is held against the closer one."""
    readings = [
        (name, one, other)
        for name, one, other in (
            ("subtotal", left.subtotal, right.subtotal),
            ("net_amount", left.net if right.net is None else None, right.subtotal),
            ("net_amount", left.subtotal, right.net if left.net is None else None),
        )
        if one is not None and other is not None
    ]
    return _difference(*min(readings, key=lambda reading: abs(reading[1] - reading[2])))


def _difference(name: str, left: object, right: object) -> Difference:
    both = isinstance(left, Decimal) and isinstance(right, Decimal)
    return Difference(
        field=name,
        left=None if left is None else _written(name, left),
        right=None if right is None else _written(name, right),
        delta=Decimal(_written(name, right - left)) if both else None,
    )


def _written(name: str, value: object) -> str:
    if isinstance(value, Decimal):
        return f"{value.normalize():f}" if name.endswith("quantity") else plain_amount(value)
    return value.isoformat() if isinstance(value, date) else str(value)


def _partners(left: Sequence[LineItem], right: Sequence[LineItem]) -> dict[int, int]:
    """Which line of the right side belongs to which line of the left side."""
    partner: dict[int, int] = {}
    free = dict.fromkeys(range(len(right)))
    keys: tuple[Callable[[LineItem], Hashable], ...] = (
        lambda line: (line.description, line.amount),
        lambda line: line.description,
    )
    for key_of in keys:
        waiting: defaultdict[Hashable, deque[int]] = defaultdict(deque)
        for j in free:
            waiting[key_of(right[j])].append(j)
        for i, line in enumerate(left):
            if i not in partner and (same := waiting.get(key_of(line))):
                partner[i] = same.popleft()
                del free[partner[i]]

    open_lines = [i for i in range(len(left)) if i not in partner]
    all_of_them = len(open_lines) * len(free) <= MOST_COMBINATIONS
    scored = sorted(
        (
            (
                fuzz.token_set_ratio(left[i].description or "", right[j].description or ""),
                -abs(i - j),
                i,
                j,
            )
            for i in open_lines
            for j in (free if all_of_them else range(i - CLOSE, i + CLOSE))
            if j in free
        ),
        reverse=True,
    )
    for score, _, i, j in scored:
        if score < SIMILAR_DESCRIPTION:
            break
        if i not in partner and j in free:
            partner[i] = j
            del free[j]
    return partner


def _compare_lines(
    left: Sequence[LineItem], right: Sequence[LineItem], currency: str | None
) -> list[Difference]:
    partner = _partners(left, right)
    differences = []
    for i, one in enumerate(left):
        if i not in partner:
            differences.append(
                Difference(field=f"line_items.{i}", left=one.description, right=None)
            )
            continue
        other = right[partner[i]]
        for name in ("quantity", "unit_price", "amount"):
            before, after = getattr(one, name), getattr(other, name)
            if before is None or after is None or _same_in_line(name, one, other, currency):
                continue
            difference = _difference(f"line_items.{i}.{name}", before, after)
            if partner[i] != i:
                difference.right_field = f"line_items.{partner[i]}.{name}"
            differences.append(difference)
    taken = set(partner.values())
    differences += [
        Difference(field=f"line_items.right.{j}", left=None, right=other.description)
        for j, other in enumerate(right)
        if j not in taken
    ]
    return differences


def _same_in_line(name: str, left: LineItem, right: LineItem, currency: str | None) -> bool:
    """Two pieces for -50.00 are as good as minus two for 50.00, if both come to -100.00."""
    one, other = getattr(left, name), getattr(right, name)
    if name == "amount":
        return _is_as_much(one, other, currency)
    if left.amount is not None and right.amount is not None:
        one, other = abs(one), abs(other)
    return _is_as_much(one, other)


def _totals(entries: Iterable[Entry], partners: Partners) -> dict[str, Decimal]:
    """What the entries of one side come to, by currency.

    Without a currency, an entry counts in the one of its partner. Totals that had nothing to
    be compared with are left out: against a list of net amounts all of them would seem to be
    missing there.
    """
    totals: defaultdict[str, Decimal] = defaultdict(Decimal)
    for entry in entries:
        pair, partner = partners.get(entry.id, (None, None))
        if entry.total is None or (pair and "total" in pair.not_compared):
            continue
        currency = entry.currency or (partner.currency if partner else None)
        totals[currency or "unknown"] += _rounded(entry.total, minor_unit(currency))
    return dict(totals)
