import type { FileKind, Job, JobKind, Stats } from "@/lib/api/types";
import { count, duration, listing, number } from "@/lib/format";

type Range = readonly [first: number, last: number];

const IN_ORDER: readonly JobKind[] = ["inspect", "read", "split", "extract", "finish", "index"];
/** What is read when it isn't a matter of certain pages. */
const CONTENT: Record<FileKind, string> = {
  pdf: "the pages",
  image: "the page",
  spreadsheet: "the sheets",
  csv: "the rows",
};

/** What is done in a step, such as "Reading pages 5–8". */
export function stepName(job: Job): string {
  return nameOf(job.kind, job.document_kind, rangesOf([job]));
}

function nameOf(kind: JobKind, file: FileKind, ranges: readonly Range[]): string {
  const pages = ranges.length ? pagesIn(ranges) : null;
  switch (kind) {
    case "inspect":
      return "Opening the file";
    case "read":
      return `Reading ${pages ?? CONTENT[file]}`;
    case "split":
      return pages ? `Finding the invoices on ${pages}` : "Finding the invoices";
    case "extract":
      return pages ? `Reading the invoices on ${pages}` : "Reading the invoices";
    case "finish":
      return "Checking the results";
    case "index":
      return `Adding ${pages ?? "the invoices"} to the search`;
  }
}

/** In order, with neighbours put together: 1 to 4 and 5 to 8 are 1 to 8. */
function rangesOf(jobs: readonly Job[]): Range[] {
  const found = jobs.flatMap(({ first_page: first, last_page: last }): Range[] =>
    first === null || last === null ? [] : [[first, last]],
  );
  const joined: Range[] = [];
  for (const [first, last] of found.sort((one, other) => one[0] - other[0])) {
    const before = joined.at(-1);
    if (before && first <= before[1] + 1) {
      joined[joined.length - 1] = [before[0], Math.max(before[1], last)];
    } else joined.push([first, last]);
  }
  return joined;
}

function pagesIn(ranges: readonly Range[]): string {
  const [only] = ranges;
  const single = ranges.length === 1 && only?.[0] === only?.[1];
  const written = ranges.map(([first, last]) =>
    first === last ? number(first) : `${number(first)}–${number(last)}`,
  );
  return `${single ? "page" : "pages"}\u00a0${listing(written)}`;
}

export type FailedFile = {
  id: string;
  filename: string;
  kind: FileKind;
  /** One of its failed jobs. Trying that one again includes the others. */
  job: string;
  at: string | null;
  problems: { step: string; message: string; tries: number }[];
};

/** Trying again is for a whole file, so what has failed is listed by file as well. */
export function byFile(jobs: readonly Job[]): FailedFile[] {
  const files = new Map<string, Job[]>();
  for (const job of jobs) {
    const known = files.get(job.document_id);
    if (known) known.push(job);
    else files.set(job.document_id, [job]);
  }
  return [...files.values()].flatMap((failed) => {
    const [first] = failed;
    if (!first) return [];
    const { document_id: id, filename, document_kind: kind } = first;
    const times = failed.flatMap(({ finished_at: at }) => at ?? []);
    const at = times.sort().at(-1) ?? null;
    return [{ id, filename, kind, job: first.id, at, problems: problemsOf(failed) }];
  });
}

/** The same trouble with many pages is one problem. */
function problemsOf(failed: readonly Job[]): FailedFile["problems"] {
  const alike = new Map<string, Job[]>();
  for (const job of failed) {
    const what = `${IN_ORDER.indexOf(job.kind)} ${job.error_message}`;
    alike.set(what, [...(alike.get(what) ?? []), job]);
  }
  return [...alike.entries()]
    .sort(([one], [other]) => Number.parseInt(one, 10) - Number.parseInt(other, 10))
    .flatMap(([, jobs]) => {
      const [first] = jobs;
      if (!first) return [];
      return {
        step: nameOf(first.kind, first.document_kind, rangesOf(jobs)),
        message: first.error_message ?? "This didn’t work.",
        tries: Math.max(...jobs.map(({ attempt }) => attempt)),
      };
    });
}

/** How much was read since yesterday at this time, and how long that took. */
export function lastDay(day: Stats["last_day"]): string {
  const { documents, failed, pages, median_seconds: median } = day;
  const read = documents - failed;
  const when = "in the last 24 hours";
  if (!documents) return `No file was read ${when}.`;
  if (!read) return `${count(failed, "file")} failed ${when}, and none was read.`;
  const inside = pages ? ` with ${count(pages, "page")}` : "";
  const sentences = [
    `${count(read, "file")}${inside} ${read === 1 ? "was" : "were"} read ${when}.`,
  ];
  if (median !== null) {
    const took = read === 1 ? "It took" : "Half of them took less than";
    sentences.push(`${took} ${duration(median)}.`);
  }
  if (failed) sentences.push(`${number(failed)} more failed.`);
  return sentences.join(" ");
}

const SOON = 60;

/** For how many seconds work has waited while nobody does any. Null while all is well. */
export function idleFor({ running, waiting, longest_wait: wait }: Stats["steps"]): number | null {
  return waiting && !running && wait > SOON ? wait : null;
}
