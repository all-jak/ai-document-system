import { expect, it } from "vitest";
import { aDocument } from "../../../tests/samples";
import { aboutFile } from "./about-file";

const NOW = new Date("2026-05-20T10:30:00Z");

it("says what kind of file it is, how large, and how long reading it took", () => {
  expect(aboutFile(aDocument({ page_count: 48, size_bytes: 1_240_000 }), NOW)).toBe(
    "PDF with 48 pages, 1.2 MB. Uploaded 30 min ago by Robin, read in 3 s.",
  );
});

it("leaves out what isn't known or goes without saying", () => {
  expect(
    aboutFile(
      aDocument({ kind: "image", page_count: 1, size_bytes: 340_000, uploaded_by: null }),
      NOW,
    ),
  ).toBe("Image, 340 KB. Uploaded 30 min ago, read in 3 s.");
  expect(aboutFile(aDocument({ status: "processing", finished_at: null }), NOW)).toBe(
    "PDF with 3 pages, 120 KB. Uploaded 30 min ago by Robin.",
  );
  expect(aboutFile(aDocument({ status: "failed", page_count: null }), NOW)).toBe(
    "PDF, 120 KB. Uploaded 30 min ago by Robin.",
  );
});

it("says no duration after a second run, which may have read a single page", () => {
  expect(aboutFile(aDocument({ run: 2 }), NOW)).toBe(
    "PDF with 3 pages, 120 KB. Uploaded 30 min ago by Robin.",
  );
});

it("doesn't pass off the blocks that a workbook is stored in as sheets", () => {
  for (const [kind, name] of [
    ["spreadsheet", "Workbook"],
    ["csv", "CSV file"],
  ] as const) {
    expect(aboutFile(aDocument({ kind, page_count: 11 }), NOW)).toMatch(
      new RegExp(`^${name}, 120 KB\\.`),
    );
  }
});
