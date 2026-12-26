"""Measure a running installation, and keep the results for the report.

The AI model reads about 1,700 invoices for all of it, which its provider charges for. With
``--small`` it is about 150, few enough for a free access. Start an installation with an empty
database and no limit on requests, then measure everything or only some parts (they are listed
below)::

    DOCINTEL_REQUESTS_PER_MINUTE=100000 python scripts/dev.py --name evaluation --fresh --no-web
    python -m evaluation.run
    python -m evaluation.run --only broken,latency

The numbers go to ``docs/evaluation/results.json`` and every single mistake to
``mistakes.json`` beside it. A part that is measured again replaces its earlier results.
``python -m evaluation.report`` then writes them into the report.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import astuple, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from evaluation import cases, crosschecks
from evaluation.cases import FIRST_SEED, FULL, PRINTED, SMALL, Case, Group, Label, Size
from evaluation.client import Installation
from evaluation.invoices import InvoiceSpec
from evaluation.questions import SHOWN, ask, questions_about
from evaluation.scoring import Found, Reading, Scoreboard, align, mistakes_in
from evaluation.synthetic import make_spec, write_form

HERE = Path(__file__).parent
RESULTS = HERE.parents[1] / "docs" / "evaluation"
DUPLICATES = frozenset({"duplicate_invoice", "possible_duplicate"})
PAPER = ("pdf", "image")
"""The kinds of document that have pages. A workbook has sheets and rows."""

type Json = dict[str, Any]


@dataclass(frozen=True)
class Handled:
    """A file after the system is done with it."""

    case: Case
    document: Json
    pairs: list[tuple[Label | None, Found | None]]

    @property
    def seconds(self) -> float:
        """From the moment a worker opened it until it was ready."""
        started, finished = (
            datetime.fromisoformat(self.document[name]) for name in ("started_at", "finished_at")
        )
        return (finished - started).total_seconds()

    @property
    def places(self) -> dict[str, int]:
        """The place in the file of each invoice, by the id it was given."""
        return {found.id: place for place, (_, found) in enumerate(self.pairs) if found}


@dataclass
class Run:
    system: Installation
    folder: Path
    first: int
    size: Size = FULL
    known: dict[str, Label] = field(default_factory=dict)
    """What is printed on each invoice that was sent, by the id it was given."""
    models: Counter[str] = field(default_factory=Counter)
    """The AI models that were asked, and how many invoices each of them read."""
    mistakes: list[Json] = field(default_factory=list)

    def send(self, files: Sequence[Case]) -> tuple[list[Handled], float]:
        """Upload files together, wait for all of them, and say how long that took."""
        started = time.perf_counter()
        answers = self.system.upload([case.path for case in files])
        if any(answer["status"] != "accepted" for answer in answers):
            raise SystemExit(
                "The installation knows some of these files already. Start it with --fresh, "
                "or use other files with --seed."
            )
        ids = [answer["document_id"] for answer in answers]
        documents = self.system.wait(ids)
        seconds = time.perf_counter() - started
        handled = []
        for case, document_id in zip(files, ids, strict=True):
            pairs = align(case.labels, self.system.invoices(document_id))
            self.known |= {found.id: label for label, found in pairs if label and found}
            self.models.update(found.model for _, found in pairs if found and found.model)
            handled.append(Handled(case, documents[document_id], pairs))
        return handled, seconds

    def judge(self, title: str, handled: Sequence[Handled], *, complete: bool = True) -> Json:
        """Hold what was read against what is printed."""
        board, reading = Scoreboard(), Reading()
        layouts: dict[str, Scoreboard] = {}
        for one in handled:
            for label, found in one.pairs:
                board.add_found(label, found)
                if one.case.layout:
                    layouts.setdefault(one.case.layout, Scoreboard()).add_found(label, found)
                if mistake := mistakes_in(label, found):
                    self.mistakes.append({"file": one.case.path.name, **mistake})
            for number, printed in enumerate(one.case.printed or (), 1):
                reading += Reading.of(printed, self.system.words(one.document["id"], number))
        result = {
            "title": title,
            "files": len(handled),
            "pages": sum(
                one.document["page_count"] or 0 for one in handled if one.document["kind"] in PAPER
            ),
            "failed": sum(one.document["status"] == "failed" for one in handled),
            "pages_lost": sum(one.document["pages_failed"] for one in handled),
            **board.described(),
        }
        if layouts:
            result["layouts"] = {
                name: {"invoices": seen.documents, "all_right": seen.exact_documents}
                for name, seen in layouts.items()
            }
        if not complete:
            del result["looks"], result["problems"]
        if reading.words:
            names = ("words", "right", "numbers", "numbers_right")
            result["reading"] = dict(zip(names, astuple(reading), strict=True))
        return result

    def groups(self, groups: dict[str, Group]) -> Json:
        results = {}
        for name, group in groups.items():
            handled, seconds = self.send(group.cases)
            results[name] = {
                **self.judge(group.title, handled, complete=group.complete),
                "seconds": round(seconds, 2),
                "seconds_per_file": spread([one.seconds for one in handled]),
                "called_duplicates": sum(
                    bool(found and found.problems & DUPLICATES)
                    for one in handled
                    for _, found in one.pairs
                ),
            }
            say(name, results[name])
        return results


def spread(values: Iterable[float]) -> Json:
    """Half of the values are at most ``half``, and 95 % of them at most ``p95``."""
    ordered = sorted(values)
    if len(ordered) < 2:
        parts = ordered * 99
    else:
        parts = statistics.quantiles(ordered, n=100, method="inclusive")
    return {
        "count": len(ordered),
        "half": round(statistics.median(ordered), 4),
        "p95": round(parts[94], 4),
        "longest": round(ordered[-1], 4),
    }


def say(name: str, result: Json) -> None:
    if "all_right" in result:
        right = f"{result['all_right']} of {result['invoices']} invoices all right"
        print(f"  {name}: {right}, {result['seconds']} s", flush=True)
    else:
        print(f"  {name}: {json.dumps(result)[:300]}", flush=True)


# --- What is measured --------------------------------------------------------


def made(run: Run) -> Json:
    """Invoices that were made for this, in many layouts and conditions."""
    return run.groups(cases.made(run.folder, run.first, run.size))


def public(run: Run) -> Json:
    """Documents and labels that others have published."""
    return run.groups(cases.public(run.size))


def volume(run: Run) -> Json:
    """A thousand pages in one file, five thousand rows in another, and comparing them."""
    printed = cases.mixed(run.first + 2000, run.size.long_pdf)
    listed = cases.rows(run.first + 10_000, 5000)
    results = {}
    for name, title, specs, write, file, other in (
        (
            "pdf",
            "A PDF of a thousand pages",
            printed,
            cases.one_pdf,
            "thousand-pages.pdf",
            "thousand-booked.xlsx",
        ),
        (
            "csv",
            "A CSV file of 5,000 rows",
            listed,
            cases.ledger,
            "five-thousand-rows.csv",
            "five-thousand-booked.csv",
        ),
    ):
        if not specs:
            continue
        long = write(run.folder / file, specs)
        started = time.perf_counter()
        [handled], _ = run.send([long])
        run.system.wait([handled.document["id"]], searchable=True)
        until_searchable = time.perf_counter() - started
        results[name] = run.judge(title, [handled]) | {
            "seconds": round(handled.seconds, 1),
            "seconds_until_searchable": round(until_searchable, 1),
            "bytes": long.path.stat().st_size,
        }
        say(name, results[name])
        planted = crosschecks.plant(specs, cases.rows(run.first + 16_000, 12), seed=run.first)
        booked = cases.ledger(run.folder / other, planted.right)
        results[f"{name}-against-ledger"] = _compared(
            run, f"{title} against a ledger of the same invoices", planted, handled, booked
        )
    return results


def _compared(
    run: Run, title: str, planted: crosschecks.Planted, left: Handled, right_side: Case
) -> Json:
    [right], _ = run.send([right_side])
    pairs, seconds = run.system.compare(left.document["id"], right.document["id"])
    here, there = left.places, right.places
    links, findings = crosschecks.reported(
        pairs, lambda side: here[side["record_id"]], lambda side: there[side["record_id"]]
    )
    result = {
        "title": title,
        "left": len(left.case.labels),
        "right": len(right_side.labels),
        "seconds": round(seconds, 3),
        **crosschecks.score(planted.links, planted.findings, links, findings),
    }
    for name, some in (
        ("not_found", planted.findings - findings),
        ("false_alarms", findings - planted.findings),
    ):
        run.mistakes += [
            {"comparison": title, name: [_number(planted, left, one), one[2]]}
            for one in sorted(some, key=str)
        ]
    say("comparison", result)
    return result


def _number(planted: crosschecks.Planted, left: Handled, finding: crosschecks.Finding) -> str:
    on_left, on_right, _ = finding
    if on_left is not None and on_left < len(left.case.labels):
        return str(left.case.labels[on_left]["invoice_number"])
    known = on_right is not None and on_right < len(planted.right)
    return str(planted.right[on_right].number) if known else "?"


def comparisons(run: Run) -> Json:
    """Two files about the same invoices that disagree in known places."""

    def specs(start: int, count: int) -> list[InvoiceSpec]:
        first = run.first + 4000 + start
        return [
            make_spec(seed, PRINTED[seed % len(PRINTED)]) for seed in range(first, first + count)
        ]

    folder, results = run.folder / "compared", {}
    (many, more), (of_scans, more_scans), (of_ours, more_theirs) = run.size.compared

    everything = specs(0, many)
    planted = crosschecks.plant(everything, specs(200, more), seed=run.first)
    [left], _ = run.send([cases.one_pdf(folder / "sent.pdf", everything)])
    results["pdf-excel"] = _compared(
        run,
        "A digital PDF against an Excel ledger",
        planted,
        left,
        cases.ledger(folder / "booked.xlsx", planted.right),
    )

    scanned = specs(210, of_scans)
    planted = crosschecks.plant(scanned, specs(240, more_scans), seed=run.first)
    [left], _ = run.send([cases.one_scan(folder / "scanned.pdf", scanned, "scan", run.first)])
    results["scan-csv"] = _compared(
        run,
        "A scanned PDF against a CSV ledger",
        planted,
        left,
        cases.ledger(folder / "booked.csv", planted.right),
    )

    ours = specs(250, of_ours)
    planted = crosschecks.plant(ours, specs(320, more_theirs), seed=run.first, lines=True)
    [left], _ = run.send([cases.one_pdf(folder / "ours.pdf", ours)])
    results["pdf-pdf"] = _compared(
        run,
        "A digital PDF against another one, line by line",
        planted,
        left,
        cases.one_pdf(folder / "theirs.pdf", planted.right),
    )
    return results


def search(run: Run) -> Json:
    """Questions about the invoices that were sent before."""
    if not run.known:
        raise SystemExit("There is nothing to search for yet. Measure `made` in the same run.")
    documents = run.system.documents()
    run.system.wait([document["id"] for document in documents], searchable=True)
    corpus, seconds = list(run.known.values()), []
    judged: dict[str, list[Json]] = {}
    for question in questions_about(corpus, seed=run.first):
        hits, took = run.system.search(question.text, SHOWN)
        seconds.append(took)
        shown = [run.known.get(hit["record_id"], {}) for hit in hits]
        judged.setdefault(question.kind, []).append(ask(question, shown, corpus))
        if question.kind != "unrelated" and not judged[question.kind][-1]["first"]:
            run.mistakes.append({"question": question.text, **judged[question.kind][-1]})
    kinds = {}
    for kind, answers in judged.items():
        kinds[kind] = {
            "questions": len(answers),
            "first_right": sum(answer["first"] for answer in answers),
            "found": sum(answer["rank"] is not None for answer in answers),
            "answered": sum(answer["shown"] > 0 for answer in answers),
            **{name: sum(one[name] for one in answers) for name in ("shown", "right", "possible")},
        }
        say(kind, kinds[kind])
    return {"invoices": len(corpus), "kinds": kinds, "seconds": spread(seconds)}


def duplicates(run: Run) -> Json:
    """Files and invoices that come in twice."""
    first, folder = run.first + 4500, run.folder / "twice"
    seeds = range(first, first + run.size.twice)
    specs = [make_spec(seed, PRINTED[seed % len(PRINTED)]) for seed in seeds]
    originals = [cases.one_pdf(folder / f"{spec.number}.pdf", [spec]) for spec in specs]
    run.send(originals)
    again = []
    for original in originals:
        copy = folder / "again" / f"copy of {original.path.name}"
        copy.parent.mkdir(exist_ok=True)
        copy.write_bytes(original.path.read_bytes())
        again.append(copy)
    answers = run.system.upload(again)
    scans = [
        cases.one_scan(folder / f"{spec.number}-scan.pdf", [spec], "scan", first) for spec in specs
    ]
    handled, _ = run.send(scans)
    named = [
        bool(found and "duplicate_invoice" in found.problems)
        for one in handled
        for _, found in one.pairs
    ]
    return {
        "files_again": len(answers),
        "files_recognised": sum(answer["status"] == "duplicate" for answer in answers),
        "scans_of_known_invoices": len(scans),
        "scans_recognised": sum(named),
    }


def broken(run: Run) -> Json:
    """Files that are damaged, hostile, or not invoices at all."""
    odd = cases.odd(run.folder, run.first + 4600)
    answers = run.system.upload([one.path for one in odd])
    documents = run.system.wait(
        [answer["document_id"] for answer in answers if answer["status"] == "accepted"]
    )
    results = []
    for one, answer in zip(odd, answers, strict=True):
        if answer["status"] == "rejected":
            ended, said = "rejected", [answer["error"]]
        else:
            document = documents[answer["document_id"]]
            ended = document["status"]
            said = [{"code": document["error_code"], "message": document["error_message"]}]
            if ended != "failed":
                said = run.system.get(f"/v1/documents/{document['id']}")["issues"]
        reason = next((issue for issue in said if issue["code"] in one.codes), None)
        results.append(
            {
                "what": one.what,
                "expected": one.ends,
                "ended": ended,
                "codes": [issue["code"] for issue in said],
                "message": reason and reason["message"],
                "right": ended == one.ends and reason is not None,
            }
        )
    healthy = cases.one_pdf(run.folder / "after.pdf", [make_spec(run.first + 4700, "classic")])
    [after], _ = run.send([healthy])
    return {
        "files": results,
        "works_afterwards": after.document["status"] in ("completed", "needs_review"),
    }


def latency(run: Run) -> Json:
    """How long one person waits: for a single file, and for each answer of the API."""
    first, folder = run.first + 5000, run.folder / "single"

    def form(path: Path, spec: InvoiceSpec) -> Case:
        write_form(spec, path)
        return Case(path, [spec.label()])

    makers: dict[str, tuple[str, Callable[[int, InvoiceSpec], Case]]] = {
        "digital": (
            "A digital PDF of one page",
            lambda seed, spec: cases.one_pdf(folder / f"{seed}.pdf", [spec]),
        ),
        "scan": (
            "A scanned page",
            lambda seed, spec: cases.one_scan(folder / f"{seed}-scan.pdf", [spec], "scan", seed),
        ),
        "photo": (
            "A bad photo",
            lambda seed, spec: cases.one_scan(folder / f"{seed}.jpg", [spec], "poor", seed),
        ),
        "workbook": (
            "An Excel workbook",
            lambda seed, spec: form(folder / f"{seed}.xlsx", spec),
        ),
    }
    folder.mkdir(parents=True, exist_ok=True)
    files, record_id, document_id = {}, "", ""
    for number, (name, (title, make)) in enumerate(makers.items()):
        ready, searchable = [], []
        for seed in range(first + 20 * number, first + 20 * number + run.size.single):
            case = make(seed, make_spec(seed, PRINTED[seed % len(PRINTED)]))
            started = time.perf_counter()
            [answer] = run.system.upload([case.path])
            document_id = answer["document_id"]
            run.system.wait([document_id], every=0.02)
            ready.append(time.perf_counter() - started)
            run.system.wait([document_id], searchable=True, every=0.02)
            searchable.append(time.perf_counter() - started)
        files[name] = {
            "title": title,
            "ready": spread(ready),
            "searchable": spread(searchable),
        }
        say(name, files[name])
    record_id = run.system.invoices(document_id)[0].id
    requests = {
        "The list of documents": ("/v1/documents", {"limit": 50}),
        "One document": (f"/v1/documents/{document_id}", {}),
        "One invoice with everything that was read": (f"/v1/records/{record_id}", {}),
        "Numbers for the overview": ("/v1/stats", {}),
        "A search by number": ("/v1/search", {"q": "INV-20"}),
        "A search by meaning": ("/v1/search", {"q": "office furniture"}),
        "A list with filters": ("/v1/search", {"status": "needs_review", "currency": "EUR"}),
    }
    answers = {}
    for name, (path, params) in requests.items():
        run.system.get(path, **params)
        answers[name] = spread(_timed(run, path, params) for _ in range(50))
    mixed = [list(requests.values())[number % len(requests)] for number in range(700)]
    started = time.perf_counter()
    with ThreadPoolExecutor(8) as pool:
        together = list(pool.map(lambda one: _timed(run, *one), mixed))
    seconds = time.perf_counter() - started
    return {
        "files": files,
        "requests": answers,
        "at_once": {"clients": 8, "per_second": round(len(mixed) / seconds), **spread(together)},
    }


def _timed(run: Run, path: str, params: Json) -> float:
    started = time.perf_counter()
    run.system.get(path, **params)
    return time.perf_counter() - started


PARTS: dict[str, Callable[[Run], Json]] = {
    "made": made,
    "public": public,
    "volume": volume,
    "search": search,
    "latency": latency,
    "comparisons": comparisons,
    "duplicates": duplicates,
    "broken": broken,
}


# --- Keeping it --------------------------------------------------------------


def _commit() -> str:
    def git(*arguments: str) -> str:
        done = subprocess.run(["git", *arguments], capture_output=True, text=True, cwd=HERE)
        return done.stdout.strip()

    changed = git("status", "--porcelain", "--", "../src")
    return git("rev-parse", "--short", "HEAD") + (" with changes" if changed else "")


def _machine() -> str:
    return f"{platform.system()} {platform.release()}, {os.cpu_count()} threads"


def _keep(path: Path, new: Json) -> None:
    """Replace what was measured again, and leave the other parts as they are."""
    kept = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(kept | new, indent=1, ensure_ascii=False)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--origin", default="http://localhost:3000")
    parser.add_argument("--email", default="admin@example.com")
    parser.add_argument("--password", default="ai-doc-system-on-this-computer")
    parser.add_argument("--only", default=",".join(PARTS), help="parts, separated by commas")
    parser.add_argument("--seed", type=int, default=FIRST_SEED, help="the first one to use")
    parser.add_argument("--small", action="store_true", help="read about 150 invoices, not 1,700")
    parser.add_argument("--machine", default=_machine(), help="a description for the report")
    options = parser.parse_args()
    wanted = options.only.split(",")
    if unknown := set(wanted) - PARTS.keys():
        parser.error(f"unknown parts: {', '.join(sorted(unknown))}")

    folder = HERE / ".cache" / "files" / str(options.seed)
    with Installation(options.url, options.email, options.password, options.origin) as system:
        run = Run(system, folder, options.seed, SMALL if options.small else FULL)
        for name in (part for part in PARTS if part in wanted):
            print(name, flush=True)
            started = time.perf_counter()
            run.mistakes, run.models = [], Counter()
            measured = PARTS[name](run)
            about = {
                "measured": f"{datetime.now().astimezone():%Y-%m-%d %H:%M}",
                "commit": _commit(),
                "machine": options.machine,
                "seed": options.seed,
                "models": dict(run.models),
                "seconds": round(time.perf_counter() - started),
            }
            _keep(RESULTS / "results.json", {name: {"about": about, **measured}})
            _keep(RESULTS / "mistakes.json", {name: run.mistakes})
            print(f"  done in {about['seconds']} s, {len(run.mistakes)} mistakes", flush=True)


if __name__ == "__main__":
    sys.exit(main())
