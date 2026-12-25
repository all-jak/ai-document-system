import { describe, expect, it } from "vitest";
import type { Document } from "@/lib/api/types";
import { aDocument } from "../../../tests/samples";
import { mergeProgress, type Progress } from "./progress";

const reading = aDocument({ status: "processing", stage: "read", page_count: 40, pages_done: 10 });

function news(change: Partial<Progress>): Progress {
  return {
    id: reading.id,
    status: "processing",
    stage: "read",
    run: reading.run,
    page_count: 40,
    pages_done: 11,
    pages_failed: 0,
    invoices_expected: null,
    invoices_done: 0,
    error_message: null,
    indexed: false,
    ...change,
  };
}

function merged(document: Document, change: Partial<Progress>) {
  return mergeProgress(document, news(change));
}

describe("news about a document that is being read", () => {
  it("moves the count of pages on", () => {
    expect(merged(reading, { pages_done: 12, pages_failed: 1 })).toMatchObject({
      pages_done: 12,
      pages_failed: 1,
      filename: reading.filename,
    });
  });

  it("never counts backwards when news of two workers cross", () => {
    expect(merged(reading, { pages_done: 9 }).pages_done).toBe(10);
  });

  it("doesn't start again once the document is finished", () => {
    const finished = aDocument({ ...reading, status: "completed", stage: null });
    expect(merged(finished, { pages_done: 39 })).toBe(finished);
  });

  it("follows a decision that changes a finished document", () => {
    const waiting = aDocument({ ...reading, status: "needs_review", stage: null });
    expect(merged(waiting, { status: "completed", stage: null }).status).toBe("completed");
  });

  it("starts over with a new run, and ignores the one before", () => {
    const finished = aDocument({ ...reading, run: 2, status: "failed", pages_done: 40 });
    expect(merged(finished, { run: 3, status: "queued", pages_done: 0 })).toMatchObject({
      run: 3,
      status: "queued",
      pages_done: 0,
    });
    expect(merged(finished, { run: 1, status: "processing" })).toBe(finished);
  });
});
