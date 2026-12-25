"""What people might type into the search, and how good the answers are.

The questions in other words and those about unrelated things were written for this
evaluation. None of them was used to choose the point at which a hit counts as related.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from docintel.domain.identity import number_key
from evaluation.scoring import same_name

type Label = dict[str, Any]

SHOWN = 10
"""How many hits are looked at."""

GOODS = (
    ("toner cartridge", "Toner cartridge, black"),
    ("copier paper", "Copier paper A4, 80 gsm"),
    ("ergonomic chair", "Ergonomic desk chair"),
    ("network switch", "Network switch, 24 port"),
    ("software licence", "Annual software licence"),
    ("hydraulic hose", "Hydraulic hose assembly"),
    ("brochures", "Printed brochures"),
    ("docking station", "Laptop docking station"),
    ("site survey", "Site survey"),
    ("packing tape", "Packing tape, 50 m"),
)
OTHER_WORDS = (
    ("stationery for the copier", "Copier paper A4, 80 gsm"),
    ("papier pour imprimante", "Copier paper A4, 80 gsm"),
    ("ink for the laser printer", "Toner cartridge, black"),
    ("Drehstuhl fürs Büro", "Ergonomic desk chair"),
    ("silla de oficina", "Ergonomic desk chair"),
    ("LAN hardware", "Network switch, 24 port"),
    ("advice from an expert", "Consulting services"),
    ("Softwarelizenz für ein Jahr", "Annual software licence"),
    ("tornillos de acero", "Stainless steel bolts M8"),
    ("Klebeband", "Packing tape, 50 m"),
    ("lamps for the office ceiling", "LED panel light"),
    ("hand protection at work", "Safety gloves, pair"),
    ("gants de travail", "Safety gloves, pair"),
    ("tubes for machines under pressure", "Hydraulic hose assembly"),
    ("inspection of the building plot", "Site survey"),
    ("server rental", "Cloud hosting, monthly"),
    ("leaflets for advertising", "Printed brochures"),
    ("folletos", "Printed brochures"),
    ("something to drink for the break room", "Coffee beans, 1 kg"),
    ("accessory for my notebook computer", "Laptop docking station"),
    ("transport of goods", "Freight handling"),
    ("warehouse racks", "Industrial shelving unit"),
    ("Lagerregal", "Industrial shelving unit"),
    ("soap and mops", "Cleaning supplies"),
    ("interpreter for a foreign language", "Translation, per page"),
)
UNRELATED = (
    "swimming pool opening hours",
    "electric guitar",
    "birth certificate",
    "cat pictures",
    "climate change report",
    "olive trees",
    "job interview tips",
    "lottery numbers",
    "headache tablets",
    "train timetable",
    "horror film",
    "summer holiday in Italy",
    "theory of relativity",
    "football boots",
    "Schwangerschaft",
)


@dataclass(frozen=True)
class Question:
    kind: str
    text: str
    wanted: Callable[[Label], bool]


def questions_about(labels: Sequence[Label], *, seed: int) -> list[Question]:
    """Questions about invoices that are there, and some about things that are not."""
    rng = random.Random(seed)

    def some(name: str, count: int) -> list[Any]:
        values = sorted({label[name] for label in labels if isinstance(label.get(name), str)})
        return rng.sample(values, min(count, len(values)))

    return [
        *(Question("number", number, _has_number(number)) for number in some("invoice_number", 40)),
        *(Question("supplier", name, _is_from(name)) for name in some("supplier_name", 25)),
        *(
            Question("amount", f"{Decimal(total):,.2f}", _has_amount(total))
            for total in some("total", 25)
        ),
        *(Question("goods", text, _has_goods(name)) for text, name in GOODS),
        *(Question("other words", text, _has_goods(name)) for text, name in OTHER_WORDS),
        *(Question("unrelated", text, lambda _: False) for text in UNRELATED),
    ]


def _has_number(number: str) -> Callable[[Label], bool]:
    key = number_key(number)
    return lambda label: number_key(label.get("invoice_number")) == key


def _is_from(name: str) -> Callable[[Label], bool]:
    return lambda label: same_name(label.get("supplier_name"), name)


def _has_amount(amount: str) -> Callable[[Label], bool]:
    def has(label: Label) -> bool:
        printed = [label.get(name) for name in ("subtotal", "tax", "total")]
        printed += [line["amount"] for line in label.get("line_items", ())]
        return amount in printed

    return has


def _has_goods(name: str) -> Callable[[Label], bool]:
    return lambda label: any(line["description"] == name for line in label.get("line_items", ()))


def ask(question: Question, shown: Sequence[Label], corpus: Sequence[Label]) -> dict[str, Any]:
    """Judge the invoices that were shown for a question, best first."""
    right = [question.wanted(label) for label in shown]
    return {
        "first": bool(right and right[0]),
        "rank": right.index(True) + 1 if any(right) else None,
        "shown": len(right),
        "right": sum(right),
        "possible": min(SHOWN, sum(map(question.wanted, corpus))),
    }
