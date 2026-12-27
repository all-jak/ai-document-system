"""Write the measured numbers into the report and the README.

    python -m evaluation.report

Everything between ``<!-- begin: name -->`` and ``<!-- end: name -->`` in these two files is
written anew from what ``evaluation.run`` has left, so no measured number in a table was typed
by hand.
"""

from __future__ import annotations

import itertools
import json
import math
import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from functools import partial
from typing import Any

from evaluation.layouts import LAYOUTS
from evaluation.run import RESULTS as FOLDER

RESULTS = FOLDER / "results.json"
REPORT = FOLDER.with_name("evaluation-report.md")
README = FOLDER.parents[1] / "README.md"

type Json = dict[str, Any]

_MARKED = re.compile(r"(<!-- begin: (\S+) -->\n).*?(<!-- end: \2 -->)", re.DOTALL)


def fill(text: str, sections: Json) -> str:
    """Replace what stands between the marks, and nothing else."""
    return _MARKED.sub(lambda part: f"{part[1]}\n{sections[part[2]]}\n\n{part[3]}", text)


# --- How numbers are written -------------------------------------------------


def percent(right: int, of: int) -> str:
    """A share of the whole that is only called all or nothing if it is."""
    if not of:
        return "–"
    share = round(100 * right / of, 1)
    if right not in (0, of):
        share = min(max(share, 0.1), 99.9)
    return f"{share:g} %"


def interval(right: int, of: int) -> tuple[float, float]:
    """Where the true share lies with 95 % certainty, after Wilson."""
    z = 1.959964
    share, spread = right / of, z * z / of
    middle = share + spread / 2
    reach = z * math.sqrt((share * (1 - share) + spread / 4) / of)
    return (middle - reach) / (1 + spread), (middle + reach) / (1 + spread)


def certain(right: int, of: int) -> str:
    low, high = interval(right, of)
    # A computer is a hair off with the ends, which would make it 101 %.
    return f"{max(math.floor(100 * low), 0)}–{min(math.ceil(100 * high), 100)} %"


def duration(seconds: float) -> str:
    if seconds < 0.1:
        return f"{1000 * seconds:.0f} ms"
    if seconds < 1:
        return f"{seconds:.2f} s"
    if seconds < 10:
        return f"{seconds:.1f} s"
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} min {rest} s".removesuffix(" 0 s") if minutes else f"{rest} s"


def table(head: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    """The first column holds words, the others numbers."""

    def line(cells: Iterable[Any]) -> str:
        texts = (f"{cell:,}" if isinstance(cell, int) else str(cell) for cell in cells)
        return "| " + " | ".join(text.replace("|", "\\|") for text in texts) + " |"

    rule = "|---|" + "---:|" * (len(head) - 1)
    return "\n".join((line(head), rule, *map(line, rows)))


# --- What has been counted ---------------------------------------------------

_RIGHT = ("correct", "correctly blank")
_FIELDS = {
    "invoice_number": "Invoice number",
    "invoice_date": "Date",
    "supplier_name": "Supplier",
    "customer_name": "Customer",
    "currency": "Currency",
    "subtotal": "Subtotal",
    "tax": "Tax",
    "total": "Total",
}
_PROBLEMS = {
    "line_amount_mismatch": "Quantity × price is not the amount of the line",
    "line_sum_mismatch": "The lines don't add up to the subtotal",
    "tax_mismatch": "The tax doesn't fit its rate",
    "total_mismatch": "Subtotal and tax don't add up to the total",
}
_ROWS = ("ledgers", "csv")
"""Lists that code copies, once the AI model has said what their columns hold. They are so long
that beside them the invoices it reads one by one would not count."""
_QUESTIONS = {
    "number": "An invoice number",
    "supplier": "The name of a supplier",
    "amount": "An amount",
    "goods": "Goods, in the words of the invoice",
    "other words": "Goods, in other words or another language",
}


def _measured(part: Json) -> Iterator[tuple[str, Json]]:
    return ((name, value) for name, value in part.items() if name != "about")


def _read(results: Json) -> list[tuple[str, Json]]:
    """Every group of files whose invoices were compared with labels."""
    long = _of_long_files(results, "")
    return [*_measured(results["public"]), *_measured(results["made"]), *long]


def _of_long_files(results: Json, what: str) -> list[tuple[str, Json]]:
    """A small measurement leaves out the PDF."""
    names = (f"{name}{what}" for name in ("pdf", "csv"))
    return [(name, results["volume"][name]) for name in names if name in results["volume"]]


def _fields(group: Json, names: Iterable[str] = _FIELDS) -> Counter[str]:
    counts: Counter[str] = Counter()
    for name in names:
        counts.update(group["fields"].get(name, {}))
    counts["all"] = counts.total()
    counts["right"] = sum(counts[outcome] for outcome in _RIGHT)
    return counts


def _lines(group: Json) -> str:
    lines = group["lines"]
    return percent(2 * lines["right"], lines["printed"] + lines["returned"])


def _all_right(group: Json) -> str:
    right, of = group["all_right"], group["invoices"]
    return f"{percent(right, of)} ({certain(right, of)})"


# --- The sections ------------------------------------------------------------


def _about(results: Json) -> str:
    rows = [
        (name.capitalize(), about["measured"], f"`{about['commit']}`", duration(about["seconds"]))
        for name, about in ((name, part["about"]) for name, part in results.items())
    ]
    machines = {part["about"]["machine"] for part in results.values()}
    models = sum((Counter(part["about"]["models"]) for part in results.values()), Counter())
    used = " and ".join(f"`{name}` ({count:,} invoices)" for name, count in models.most_common())
    return f"AI model: {used}. Computer: {'; '.join(sorted(machines))}.\n\n" + table(
        ("Part", "Measured", "Commit", "It took"), rows
    )


def _data(results: Json) -> str:
    return table(
        ("Group", "Files", "Pages", "Invoices", "Fields", "Line items"),
        (
            (
                group["title"],
                group["files"],
                group["pages"] or "–",
                group["invoices"],
                _fields(group)["all"],
                group["lines"]["printed"],
            )
            for _, group in _read(results)
        ),
    )


def _accuracy(results: Json) -> str:
    def rows() -> Iterator[tuple[Any, ...]]:
        for _, group in _read(results):
            counts = _fields(group)
            yield (
                group["title"],
                percent(counts["right"], counts["all"]),
                *(counts[name] for name in ("wrong", "missed", "invented")),
                _lines(group),
                _all_right(group),
            )

    absent, made_up = (
        sum(group[name] for _, group in _read(results)) for name in ("absent", "made_up")
    )
    return (
        table(
            ("Group", "Fields right", "Wrong", "Missed", "Invented", "Line items", "All right"),
            rows(),
        )
        + f"\n\n{_were(absent)} not found at all, which counts as a miss in every field. "
        f"{_were(made_up)} reported that {'does' if made_up == 1 else 'do'} not exist."
    )


def _were(invoices: int) -> str:
    return "1 invoice was" if invoices == 1 else f"{invoices or 'No'} invoices were"


def _layouts(results: Json, kind: str) -> str:
    """How many invoices of each layout were read without any mistake."""
    conditions = {"digital": "Digital", "scanned": "Scanned", "photos": "Badly photographed"}
    made = results["made"]
    parts = [made.get(f"{kind}-{name}", {}).get("layouts", {}) for name in conditions]
    if not any(parts):
        return "*Not part of this measurement.*"

    def cell(counts: Json | None) -> str:
        return f"{counts['all_right']} of {counts['invoices']}" if counts else "–"

    return table(
        ("Layout", *conditions.values()),
        (
            (LAYOUTS[layout].title, *(cell(part.get(layout)) for part in parts))
            for layout in dict.fromkeys(itertools.chain(*parts))
        ),
    )


def _by_field(results: Json) -> str:
    """Only for pages: in a workbook, a value is found by the name of its column."""
    parts = [*_measured(results["public"]), *_measured(results["made"])]
    groups = [(name, group) for name, group in parts if group["pages"]]
    short = [name.replace("-", " ").capitalize() for name, _ in groups]

    def share(group: Json, name: str) -> str:
        counts = _fields(group, (name,))
        return percent(counts["right"], counts["all"])

    return table(
        ("Field", *short),
        ((text, *(share(group, name) for _, group in groups)) for name, text in _FIELDS.items()),
    )


def _looks(results: Json) -> str:
    def rows() -> Iterator[tuple[Any, ...]]:
        for _, group in _read(results):
            if looks := group.get("looks"):
                wrong = looks["caught"] + looks["slipped_through"]
                yield (
                    group["title"],
                    looks["straight_through"],
                    looks["needless_looks"],
                    looks["caught"],
                    looks["slipped_through"],
                    percent(looks["caught"], wrong),
                )

    return table(
        ("Group", "In order, passed", "In order, asked", "Wrong, asked", "Wrong, passed", "Caught"),
        rows(),
    )


def _problems(results: Json) -> str:
    seen: dict[str, Counter[str]] = {}
    for _, group in _read(results):
        for code, counts in group.get("problems", {}).items():
            seen.setdefault(code, Counter()).update(counts)

    def name(code: str) -> str:
        kind, _, field = code.partition(":")
        return _PROBLEMS[kind] if not field else f"{_FIELDS[field]} is missing"

    order = [*(f"missing_field:{field}" for field in _FIELDS), *_PROBLEMS]
    return table(
        ("What is wrong with the printed invoice", "Invoices", "Named", "Sent to a person"),
        (
            (
                name(code),
                seen[code]["expected"],
                percent(seen[code]["named"], seen[code]["expected"]),
                percent(seen[code]["flagged"], seen[code]["expected"]),
            )
            for code in sorted(seen, key=order.index)
        ),
    )


def _reading(results: Json) -> str:
    return table(
        ("Group", "Words", "Letter for letter", "Words with digits", "Letter for letter"),
        (
            (
                group["title"],
                group["reading"]["words"],
                percent(group["reading"]["right"], group["reading"]["words"]),
                group["reading"]["numbers"],
                percent(group["reading"]["numbers_right"], group["reading"]["numbers"]),
            )
            for _, group in _read(results)
            if "reading" in group
        ),
    )


def _times(results: Json) -> str:
    rows = [
        (
            file["title"],
            file["ready"]["count"],
            duration(file["ready"]["half"]),
            duration(file["ready"]["longest"]),
            duration(file["searchable"]["half"]),
        )
        for _, file in _measured(results["latency"]["files"])
    ]
    for _, long in _of_long_files(results, ""):
        took = duration(long["seconds"])
        rows.append((long["title"], 1, took, "–", duration(long["seconds_until_searchable"])))
    head = ("File", "Measured", "Ready: half within", "Longest", "Searchable: half within")
    return table(head, rows)


def _throughput(results: Json) -> str:
    def rows() -> Iterator[tuple[Any, ...]]:
        for _, group in _read(results):
            seconds = group["seconds"]
            pages = group["pages"]
            yield (
                group["title"],
                group["files"],
                pages or "–",
                duration(seconds),
                f"{pages * 60 / seconds:,.0f}" if pages else "–",
                f"{group['invoices'] * 60 / seconds:,.0f}",
            )

    return table(
        ("Group", "Files", "Pages", "All ready after", "Pages a minute", "Invoices a minute"),
        rows(),
    )


def _healthy(results: Json) -> tuple[int, int, int, int]:
    """Files, files that failed, pages, and pages that could not be read."""
    groups = [group for _, group in _read(results)]
    return tuple(  # type: ignore[return-value]
        sum(group[name] for group in groups) for name in ("files", "failed", "pages", "pages_lost")
    )


def _success(results: Json) -> str:
    files, failed, pages, lost = _healthy(results)
    odd = results["broken"]["files"]
    right = sum(one["right"] for one in odd)
    return table(
        ("Files", "Sent", "Ended as they should", "Share"),
        (
            ("Healthy files", files, files - failed, percent(files - failed, files)),
            ("Pages of these files", pages, pages - lost, percent(pages - lost, pages)),
            ("Damaged, hostile or unrelated files", len(odd), right, percent(right, len(odd))),
        ),
    )


def _broken(results: Json) -> str:
    ends = {"rejected": "Refused at once", "failed": "Failed", "needs_review": "Sent to a person"}
    lines = ["| File | What happens | What people are told |", "|---|---|---|"]
    for one in results["broken"]["files"]:
        happened = ends.get(one["ended"], one["ended"])
        told = one["message"] or f"not what was expected: {', '.join(map(str, one['codes']))}"
        lines.append(f"| {one['what']} | {happened} | {told} |")
    return "\n".join(lines)


def _comparisons(results: Json) -> str:
    groups = [value for _, value in _measured(results["comparisons"])]
    groups += [value for _, value in _of_long_files(results, "-against-ledger")]
    return table(
        (
            "Comparison",
            "Invoices",
            "Pairs right",
            "Differences planted",
            "Found",
            "False alarms",
            "It took",
        ),
        (
            (
                one["title"],
                f"{one['left']:,} and {one['right']:,}",
                f"{one['pairs_right']:,} of {one['pairs']:,}",
                one["planted"],
                f"{one['found']:,} ({percent(one['found'], one['planted'])})",
                one["false_alarms"],
                duration(one["seconds"]),
            )
            for one in groups
        ),
    )


def _duplicates(results: Json) -> str:
    twice = results["duplicates"]
    false = sum(group.get("called_duplicates", 0) for _, group in _read(results))
    of = sum(group["invoices"] for _, group in _read(results) if "called_duplicates" in group)
    return table(
        ("What was sent", "Count", "Called a duplicate"),
        (
            (
                "The same file again, under another name",
                twice["files_again"],
                twice["files_recognised"],
            ),
            (
                "A scan of an invoice that had come as a digital PDF",
                twice["scans_of_known_invoices"],
                twice["scans_recognised"],
            ),
            ("Invoices that came only once", of, false),
        ),
    )


def _search(results: Json) -> str:
    kinds = results["search"]["kinds"]
    nothing = kinds["unrelated"]
    found = table(
        ("Question", "Asked", "First hit is right", "Right one among ten", "Hits that are right"),
        (
            (
                text,
                kinds[name]["questions"],
                kinds[name]["first_right"],
                kinds[name]["found"],
                percent(kinds[name]["right"], kinds[name]["shown"]),
            )
            for name, text in _QUESTIONS.items()
        ),
    )
    return (
        f"{found}\n\nAnother {nothing['questions']} questions were about things that are on no "
        f"invoice. The right answer is none, but {nothing['answered']} of them got hits, "
        f"{nothing['shown']} in all."
    )


def _requests(results: Json) -> str:
    latency = results["latency"]
    together = latency["at_once"]
    return table(
        ("Request", "Asked", "Half within", "95 % within", "Longest"),
        (
            *((name, *_waits(waits)) for name, waits in latency["requests"].items()),
            (f"All of these from {together['clients']} clients at once", *_waits(together)),
        ),
    )


def _waits(spread: Json) -> tuple[Any, ...]:
    return (spread["count"], *(duration(spread[name]) for name in ("half", "p95", "longest")))


def _summary(results: Json) -> str:
    return f"{_read_in_short(results)}\n\n{_rest_in_short(results)}"


def _read_in_short(results: Json) -> str:
    made, public = results["made"], results["public"]

    def row(title: str, group: Json) -> tuple[Any, ...]:
        counts, invoices = _fields(group), group["invoices"]
        right = percent(counts["right"], counts["all"])
        return title, invoices, right, percent(group["all_right"], invoices)

    return table(
        ("What was read", "Invoices", "Fields right", "Everything right"),
        (
            row("Published scans of invoices", public["public-invoices"]),
            row("Published pictures of made-up invoices", public["public-layouts"]),
            row("Published photos of till receipts", public["public-receipts"]),
            row("Layouts kept aside until the measurement, digital PDF", made["unseen-digital"]),
            row("The same layouts, scanned", made["unseen-scanned"]),
            row("The same layouts, badly photographed", made["unseen-photos"]),
            row("Rows of ledgers: XLSX, XLS, CSV", made["ledgers"]),
        ),
    )


def _rest_in_short(results: Json) -> str:
    files, failed, _pages, _lost = _healthy(results)
    odd = results["broken"]["files"]
    compared = [
        *_measured(results["comparisons"]),
        *_of_long_files(results, "-against-ledger"),
    ]
    copied = [value for name, value in compared if name == "csv-against-ledger"]
    others = [value for name, value in compared if name != "csv-against-ledger"]
    wait = {name: one["ready"]["half"] for name, one in _measured(results["latency"]["files"])}
    read = [group for name, group in _read(results) if name not in _ROWS]
    rows_of_ledgers = [group for name, group in _read(results) if name in _ROWS]
    asked = [kind for name, kind in results["search"]["kinds"].items() if name in _QUESTIONS]
    rows = (
        (
            "Invoices with something wrong that were sent to a person",
            _caught(read),
        ),
        ("The same for rows of ledgers", _caught(rows_of_ledgers)),
        ("Healthy files processed", f"{percent(files - failed, files)} of {files:,}"),
        ("Healthy files that failed", f"{percent(failed, files)}"),
        (
            "Broken or unrelated files handled as intended",
            f"{sum(one['right'] for one in odd)} of {len(odd)}",
        ),
        (
            "Time for one digital page, one scanned page, one bad photo",
            ", ".join(duration(wait[name]) for name in ("digital", "scan", "photo")),
        ),
        *(
            (f"Time for a PDF of {long['pages']:,} pages", duration(long["seconds"]))
            for name, long in _of_long_files(results, "")
            if name == "pdf"
        ),
        ("Planted differences found, PDF or scan against another file", _noticed(others)),
        ("Planted differences found, one ledger against another", _noticed(copied)),
        (
            "Searches with the right invoice first",
            f"{sum(kind['first_right'] for kind in asked)} of "
            f"{sum(kind['questions'] for kind in asked)}",
        ),
    )
    return table(("What else was measured", "Result"), rows)


def _caught(groups: Iterable[Json]) -> str:
    looks = sum((Counter(group.get("looks", {})) for group in groups), Counter())
    wrong = looks["caught"] + looks["slipped_through"]
    return f"{percent(looks['caught'], wrong)} of {wrong:,}"


def _noticed(compared: Iterable[Json]) -> str:
    counts = sum((Counter(_numbers(one)) for one in compared), Counter())
    false = counts["false_alarms"]
    share = percent(counts["found"], counts["planted"])
    return f"{share} of {counts['planted']:,}, {false} false alarm{'' if false == 1 else 's'}"


def _numbers(compared: Json) -> dict[str, int]:
    return {name: compared[name] for name in ("planted", "found", "false_alarms")}


SECTIONS: dict[str, Callable[[Json], str]] = {
    "summary": _summary,
    "about": _about,
    "data": _data,
    "accuracy": _accuracy,
    "fields": _by_field,
    "unseen-layouts": partial(_layouts, kind="unseen"),
    "known-layouts": partial(_layouts, kind="known"),
    "looks": _looks,
    "problems": _problems,
    "reading": _reading,
    "success": _success,
    "broken": _broken,
    "times": _times,
    "throughput": _throughput,
    "comparisons": _comparisons,
    "duplicates": _duplicates,
    "search": _search,
    "requests": _requests,
}


def measured() -> Json:
    """What the last run has left. Nothing if there was none yet."""
    return json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}


def sections(results: Json) -> dict[str, str]:
    if not results:
        return dict.fromkeys(SECTIONS, "*Not measured yet.*")
    return {name: write(results) for name, write in SECTIONS.items()}


def main() -> None:
    written = sections(measured())
    for path in (REPORT, README):
        text = fill(path.read_text(encoding="utf-8"), written)
        path.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
