import { describe, expect, it } from "vitest";
import type { Job, Stats } from "@/lib/api/types";
import { aJob } from "../../../tests/samples";
import { byFile, idleFor, lastDay, stepName } from "./steps";

/** Numbers never stand alone at the start of a line, which the eye doesn't see here. */
const plain = (text: string) => text.replaceAll("\u00a0", " ");

describe("a step in words", () => {
  it.each<[Partial<Job>, string]>([
    [{ kind: "inspect", first_page: null, last_page: null }, "Opening the file"],
    [{ kind: "read", first_page: 5, last_page: 8 }, "Reading pages 5–8"],
    [{ kind: "read", first_page: 1200, last_page: 1200 }, "Reading page 1,200"],
    [{ kind: "split", first_page: 1, last_page: 20 }, "Finding the invoices on pages 1–20"],
    [{ kind: "extract", first_page: 1, last_page: 20 }, "Reading the invoices on pages 1–20"],
    [{ kind: "finish", first_page: null, last_page: null }, "Checking the results"],
    [{ kind: "index", first_page: 1, last_page: 4 }, "Adding pages 1–4 to the search"],
    [{ kind: "index", first_page: null, last_page: null }, "Adding the invoices to the search"],
  ])("%o", (change, name) => {
    expect(plain(stepName(aJob(change)))).toBe(name);
  });

  it.each([
    ["spreadsheet", "Reading the sheets"],
    ["csv", "Reading the rows"],
  ] as const)("doesn't speak of pages for a %s", (document_kind, name) => {
    const about = { document_kind, first_page: null, last_page: null };
    expect(stepName(aJob({ kind: "read", ...about }))).toBe(name);
    expect(stepName(aJob({ kind: "split", ...about }))).toBe("Finding the invoices");
    expect(stepName(aJob({ kind: "extract", ...about }))).toBe("Reading the invoices");
  });
});

describe("what has failed", () => {
  const lost = "The worker stopped before it was finished.";
  const refused = "The service refused the document.";

  it("is put together by file, with the pages in their order", () => {
    const files = byFile([
      aJob({ id: "3", document_id: "a", first_page: 9, last_page: 12, attempt: 4 }),
      aJob({ id: "2", document_id: "b", filename: "april.pdf", first_page: 1, last_page: 1 }),
      aJob({ id: "1", document_id: "a", first_page: 1, last_page: 4, attempt: 2 }),
    ]);
    expect(files.map(({ id, filename }) => [id, filename])).toEqual([
      ["a", "march.pdf"],
      ["b", "april.pdf"],
    ]);
    const [march] = files;
    expect(march?.problems.map(({ step, ...rest }) => ({ step: plain(step), ...rest }))).toEqual([
      { step: "Reading pages 1–4 and 9–12", message: lost, tries: 4 },
    ]);
  });

  it("names a long run of pages once", () => {
    const [file] = byFile(
      [61, 41, 21, 1].map((first) =>
        aJob({ id: `${first}`, first_page: first, last_page: first + 19 }),
      ),
    );
    expect(file?.problems.map(({ step }) => plain(step))).toEqual(["Reading pages 1–80"]);
  });

  it("keeps different problems apart, earlier steps first", () => {
    const [file] = byFile([
      aJob({ id: "2", kind: "extract", first_page: 2, last_page: 2, error_message: refused }),
      aJob({ id: "1", kind: "read", first_page: 7, last_page: 7 }),
    ]);
    expect(file?.problems.map(({ step, message }) => [plain(step), message])).toEqual([
      ["Reading page 7", lost],
      ["Reading the invoices on page 2", refused],
    ]);
  });

  it("happened when the last of it did, and any of it leads to another try", () => {
    const [file] = byFile([
      aJob({ id: "2", finished_at: "2026-05-20T10:00:04Z" }),
      aJob({ id: "1", finished_at: "2026-05-20T10:09:00Z" }),
    ]);
    expect(file).toMatchObject({ at: "2026-05-20T10:09:00Z", job: "2" });
  });
});

describe("the last day in a sentence", () => {
  const day = (documents: number, failed: number, pages: number, median: number | null) =>
    plain(lastDay({ documents, failed, pages, median_seconds: median }));

  it("says how much was read and how long it took", () => {
    expect(day(1010, 0, 7400, 3.14)).toBe(
      "1,010 files with 7,400 pages were read in the last 24 hours. Half of them took less than 3.1 s.",
    );
    expect(day(1, 0, 1, 4.2)).toBe(
      "1 file with 1 page was read in the last 24 hours. It took 4.2 s.",
    );
  });

  it("leaves out what there is nothing to say about", () => {
    expect(day(3, 0, 0, null)).toBe("3 files were read in the last 24 hours.");
    expect(day(0, 0, 0, null)).toBe("No file was read in the last 24 hours.");
  });

  it("counts what failed apart", () => {
    expect(day(12, 2, 74, null)).toBe(
      "10 files with 74 pages were read in the last 24 hours. 2 more failed.",
    );
    expect(day(2, 2, 0, null)).toBe("2 files failed in the last 24 hours, and none was read.");
    expect(day(1, 1, 0, null)).toBe("1 file failed in the last 24 hours, and none was read.");
  });
});

describe("work that nobody does", () => {
  const steps: Stats["steps"] = {
    running: 0,
    waiting: 3,
    failed: 0,
    files_with_failures: 0,
    longest_wait: 250,
  };

  it("has waited for more than a minute while nothing runs", () => {
    expect(idleFor(steps)).toBe(250);
    expect(idleFor({ ...steps, longest_wait: 40 })).toBeNull();
    expect(idleFor({ ...steps, running: 1 })).toBeNull();
    expect(idleFor({ ...steps, waiting: 0, longest_wait: 0 })).toBeNull();
  });
});
