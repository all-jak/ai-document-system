"""Scoring extracted invoices against labels."""

from __future__ import annotations

import re
from collections import Counter, deque
from collections.abc import Iterable, Sequence
from dataclasses import astuple, dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from itertools import pairwise
from typing import Any, Self

from rapidfuzz import fuzz

from docintel.domain.identity import company_similarity, number_key
from docintel.domain.invoice import SCALAR_FIELDS, Invoice, LineItem

_ADDRESS = re.compile(r"^(?:\d|unit\b|psc\b|us[a-z]{2,3}\b|box\b|p\.?o\b)", re.IGNORECASE)
SAME_NAME = 0.9
SAME_DESCRIPTION = 80


class Outcome(Enum):
    CORRECT = "correct"
    CORRECT_BLANK = "correctly blank"
    WRONG = "wrong"
    MISSED = "missed"
    INVENTED = "invented"


def same_name(labelled: str | dict[str, str] | None, name: str) -> bool:
    """Whether a company is the labelled one. Some labels have its address in the same text."""
    if not isinstance(labelled, dict):
        return company_similarity(name, labelled) >= SAME_NAME
    text = " ".join(labelled["name_and_address"].split())
    given = " ".join(name.split())
    rest = text[len(given) :].strip(" ,")
    squashed = re.sub(r"\W", "", text).casefold(), re.sub(r"\W", "", given).casefold()
    return squashed[0].startswith(squashed[1]) and bool(_ADDRESS.match(rest))


def _same(name: str, expected: Any, actual: Any) -> bool:
    if name in ("supplier_name", "customer_name"):
        return same_name(expected, actual)
    if isinstance(actual, Decimal):
        return actual == Decimal(expected)
    if isinstance(actual, date):
        return actual.isoformat() == expected
    if name == "invoice_number":
        return number_key(actual) == number_key(expected)
    return actual == expected


def compare(label: dict[str, Any], invoice: Invoice) -> dict[str, Outcome]:
    """What happened to each labelled field."""
    outcomes = {}
    for name in SCALAR_FIELDS:
        if name not in label:
            continue
        expected, actual = label[name], getattr(invoice, name).value
        if expected is None:
            outcomes[name] = Outcome.CORRECT_BLANK if actual is None else Outcome.INVENTED
        elif actual is None:
            outcomes[name] = Outcome.MISSED
        else:
            same = _same(name, expected, actual)
            outcomes[name] = Outcome.CORRECT if same else Outcome.WRONG
    return outcomes


_NUMBERS = ("quantity", "unit_price", "amount")


def unmatched_lines(
    expected: list[dict[str, Any]], invoice: Invoice
) -> tuple[list[dict[str, Any]], list[LineItem]]:
    """The labelled lines that were not returned with the right text and numbers, and the
    returned ones that belong to none."""

    def letters(text: str | None) -> str:
        return re.sub(r"\W", "", text or "").casefold()

    def same(wanted: dict[str, Any], item: LineItem) -> bool:
        return all(
            wanted.get(name) is None or getattr(item, name) == Decimal(wanted[name])
            for name in _NUMBERS
        ) and (
            fuzz.ratio(letters(wanted["description"]), letters(item.description))
            >= SAME_DESCRIPTION
        )

    left, missing = list(invoice.line_items), []
    for wanted in expected:
        place = next((n for n, item in enumerate(left) if same(wanted, item)), None)
        if place is None:
            missing.append(wanted)
        else:
            del left[place]
    return missing, left


_LOOKS = ("straight_through", "caught", "needless_looks", "slipped_through")


@dataclass(frozen=True)
class Found:
    """What the system says about one invoice."""

    invoice: Invoice
    flagged: bool = False
    """A person is asked to look at it."""
    problems: frozenset[str] = frozenset()
    """Codes of the problems it names. Missing fields are written ``missing_field:total``."""
    id: str = ""
    model: str | None = None


def align(
    labels: Sequence[dict[str, Any]], found: Sequence[Found]
) -> list[tuple[dict[str, Any] | None, Found | None]]:
    """Pair the invoices of one file with its labels: by number, and those whose number is
    unknown by what they say and by the neighbours they stand between."""
    by_number: dict[str, deque[int]] = {}
    for place, one in enumerate(found):
        if key := number_key(one.invoice.invoice_number.value):
            by_number.setdefault(key, deque()).append(place)
    chosen: dict[int, int] = {}
    for number, label in enumerate(labels):
        places = by_number.get(number_key(label.get("invoice_number")) or "")
        if places:
            chosen[number] = places.popleft()
    taken = set(chosen.values())
    for before, after in pairwise((-1, *sorted(chosen), len(labels))):
        first, last = sorted((chosen.get(before, -1), chosen.get(after, len(found))))
        closest = sorted(
            (-_agreement(labels[number], found[place]), number, place)
            for number in range(before + 1, after)
            for place in range(first + 1, last)
            if place not in taken
        )
        for _, number, place in closest:
            if number not in chosen and place not in taken:
                chosen[number] = place
                taken.add(place)
    pairs: list[tuple[dict[str, Any] | None, Found | None]] = [
        (label, found[chosen[number]] if number in chosen else None)
        for number, label in enumerate(labels)
    ]
    return pairs + [(None, one) for place, one in enumerate(found) if place not in taken]


def _agreement(label: dict[str, Any], one: Found) -> int:
    """How many of the values are the same."""
    return sum(outcome is Outcome.CORRECT for outcome in compare(label, one.invoice).values())


_GOOD = frozenset({Outcome.CORRECT, Outcome.CORRECT_BLANK})


def mistakes_in(label: dict[str, Any] | None, found: Found | None) -> dict[str, Any] | None:
    """What was read wrongly, and problems of the page that nobody was told about."""

    def text(value: Any) -> str | None:
        return None if value is None else str(value)

    if label is None:
        number = found.invoice.invoice_number.value if found else None
        return {"invoice": number, "made_up": True}
    if found is None:
        return {"invoice": label.get("invoice_number"), "absent": True}
    fields = {
        name: {"printed": label[name], "read": text(getattr(found.invoice, name).value)}
        for name, outcome in compare(label, found.invoice).items()
        if outcome not in _GOOD
    }
    missing, needless = (
        unmatched_lines(label["line_items"], found.invoice) if "line_items" in label else ([], [])
    )
    mistakes: dict[str, Any] = {"invoice": label.get("invoice_number")}
    if fields or missing or needless:
        names = ("description", *_NUMBERS)
        mistakes |= {
            "fields": fields,
            "lines_printed": [[line.get(name) for name in names] for line in missing],
            "lines_read": [[text(getattr(line, name)) for name in names] for line in needless],
            "flagged": found.flagged,
        }
    if not found.flagged and (unnoticed := problems_in(label)):
        mistakes["unnoticed"] = sorted(unnoticed)
    return mistakes if len(mistakes) > 1 else None


_NEEDED = {
    "invoice": ("invoice_number", "invoice_date", "supplier_name", "customer_name", "total"),
    "receipt": ("invoice_date", "supplier_name", "total"),
    "ledger_entry": ("invoice_number", "invoice_date", "total"),
}


def problems_in(label: dict[str, Any]) -> set[str]:
    """What is wrong with the printed invoice itself, however well it is read."""
    needed = _NEEDED.get(label.get("document_type", "invoice"), ())
    missing = {f"missing_field:{name}" for name in needed if name in label and label[name] is None}
    return missing | set(label.get("expected_issues", ()))


@dataclass(frozen=True)
class Reading:
    """How many of the printed words were read letter for letter."""

    words: int = 0
    right: int = 0
    numbers: int = 0
    """Those of the words that have a digit in them."""
    numbers_right: int = 0

    @classmethod
    def of(cls, printed: Iterable[str], read: Iterable[str]) -> Self:
        there = Counter(printed)
        both = there & Counter(read)

        def numbers(words: Counter[str]) -> int:
            return sum(count for word, count in words.items() if any(map(str.isdigit, word)))

        return cls(there.total(), both.total(), numbers(there), numbers(both))

    def __add__(self, other: Reading) -> Reading:
        return Reading(*(a + b for a, b in zip(astuple(self), astuple(other), strict=True)))


@dataclass
class Scoreboard:
    documents: int = 0
    exact_documents: int = 0
    """Every labelled field and every line item right."""
    fields: dict[str, Counter[Outcome]] = field(default_factory=dict)
    items_right: int = 0
    items_expected: int = 0
    items_returned: int = 0
    absent: int = 0
    """Labelled invoices that the system did not return at all."""
    made_up: int = 0
    """Returned invoices that are not in the file."""
    straight_through: int = 0
    """Nothing wrong with the page or the reading, and nobody is asked to look."""
    caught: int = 0
    """Something is wrong with the page or the reading, and somebody is asked to look."""
    needless_looks: int = 0
    slipped_through: int = 0
    """Something is wrong and nobody is told. The number that matters most."""
    problems: dict[str, Counter[str]] = field(default_factory=dict)
    """For each kind of problem on the page how often it was expected, named, and flagged."""

    def add_found(self, label: dict[str, Any] | None, found: Found | None) -> None:
        """Count one invoice together with whether it was sent to a person."""
        if label is None:
            self.made_up += 1
            return
        if found is None:
            self.absent += 1
            found = Found(Invoice())
        exact_before = self.exact_documents
        self.add(label, found.invoice)
        expected = problems_in(label)
        wrong = bool(expected) or self.exact_documents == exact_before
        self.caught += wrong and found.flagged
        self.slipped_through += wrong and not found.flagged
        self.needless_looks += not wrong and found.flagged
        self.straight_through += not wrong and not found.flagged
        for code in expected:
            counts = self.problems.setdefault(code, Counter())
            counts["expected"] += 1
            counts["named"] += code in found.problems
            counts["flagged"] += found.flagged

    def add(self, label: dict[str, Any], invoice: Invoice) -> dict[str, Outcome]:
        outcomes = compare(label, invoice)
        for name, outcome in outcomes.items():
            self.fields.setdefault(name, Counter())[outcome] += 1
        exact = all(outcome in _GOOD for outcome in outcomes.values())
        if "line_items" in label:
            missing, needless = unmatched_lines(label["line_items"], invoice)
            self.items_right += len(label["line_items"]) - len(missing)
            self.items_expected += len(label["line_items"])
            self.items_returned += len(invoice.line_items)
            exact = exact and not missing and not needless
        self.documents += 1
        self.exact_documents += exact
        return outcomes

    def merge(self, other: Scoreboard) -> None:
        self.documents += other.documents
        self.exact_documents += other.exact_documents
        self.items_right += other.items_right
        self.items_expected += other.items_expected
        self.items_returned += other.items_returned
        for name in ("absent", "made_up", *_LOOKS):
            setattr(self, name, getattr(self, name) + getattr(other, name))
        for name, counts in other.fields.items():
            self.fields.setdefault(name, Counter()).update(counts)
        for name, seen in other.problems.items():
            self.problems.setdefault(name, Counter()).update(seen)

    def described(self) -> dict[str, Any]:
        """All counts, in a form that can be kept in a file."""
        return {
            "invoices": self.documents,
            "all_right": self.exact_documents,
            "absent": self.absent,
            "made_up": self.made_up,
            "fields": {
                name: {outcome.value: count for outcome, count in counts.items()}
                for name, counts in self.fields.items()
            },
            "lines": {
                "printed": self.items_expected,
                "returned": self.items_returned,
                "right": self.items_right,
            },
            "looks": {name: getattr(self, name) for name in _LOOKS},
            "problems": {code: dict(counts) for code, counts in sorted(self.problems.items())},
        }

    def _counts(self, name: str | None) -> Counter[Outcome]:
        if name:
            return self.fields.get(name, Counter())
        return sum(self.fields.values(), Counter())

    def accuracy(self, name: str | None = None) -> float:
        counts = self._counts(name)
        right = counts[Outcome.CORRECT] + counts[Outcome.CORRECT_BLANK]
        return right / counts.total() if counts else 0.0

    @property
    def invented(self) -> int:
        return self._counts(None)[Outcome.INVENTED]

    @property
    def wrong(self) -> int:
        return self._counts(None)[Outcome.WRONG]

    @property
    def missed(self) -> int:
        return self._counts(None)[Outcome.MISSED]

    @property
    def item_f1(self) -> float:
        total = self.items_expected + self.items_returned
        return 2 * self.items_right / total if total else 1.0

    @property
    def exact_rate(self) -> float:
        return self.exact_documents / self.documents if self.documents else 0.0
