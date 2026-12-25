import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Document } from "@/lib/api/types";
import { aDocument } from "../../tests/samples";
import { PageMarks, progressText } from "./page-marks";

const reading = (change: Partial<Document>) =>
  aDocument({ status: "processing", stage: "read", pages_done: 0, ...change });

describe("how far the reading has come", () => {
  it("counts the pages of something printed", () => {
    const document = reading({ page_count: 48, pages_done: 11, pages_failed: 1 });
    expect(progressText(document)).toBe("Reading page 13 of 48");
    render(<PageMarks document={document} />);
    const bar = screen.getByRole("progressbar", { name: "Pages read" });
    expect(bar).toHaveAttribute("aria-valuenow", "12");
    expect(bar).toHaveAttribute("aria-valuemax", "48");
  });

  it("counts the invoices on them once it is known how many there are", () => {
    const pages = { page_count: 48, pages_done: 48 };
    const looking = reading({ ...pages, stage: "split", invoices_expected: null });
    expect(progressText(looking)).toBe("Finding the invoices on 48 pages");
    const found = reading({ ...pages, stage: "extract", invoices_expected: 31, invoices_done: 4 });
    expect(progressText(found)).toBe("Reading invoice 5 of 31");
    render(<PageMarks document={found} />);
    const bar = screen.getByRole("progressbar", { name: "Invoices read" });
    expect(bar).toHaveAttribute("aria-valuenow", "4");
    expect(bar).toHaveAttribute("aria-valuemax", "31");
  });

  it("doesn't count a single invoice", () => {
    const one = { page_count: 2, pages_done: 2, invoices_expected: 1, invoices_done: 0 };
    const document = reading({ ...one, stage: "extract" });
    expect(progressText(document)).toBe("Reading the invoice");
    render(<PageMarks document={document} />);
    const bar = screen.getByRole("progressbar", { name: "Pages read" });
    expect(bar).toHaveAttribute("aria-valuenow", "2");
  });

  it("counts only the invoices in a workbook, which has no pages", () => {
    const ledger = { kind: "spreadsheet", page_count: 10 } as const;
    expect(progressText(reading({ ...ledger, stage: "read" }))).toBe("Reading the sheets");
    const looking = reading({ ...ledger, stage: "split", invoices_expected: null });
    expect(progressText(looking)).toBe("Finding the invoices");
    const { rerender } = render(<PageMarks document={looking} />);
    expect(screen.queryByRole("progressbar")).toBeNull();
    const list = { ...ledger, invoices_expected: 2000, invoices_done: 1200 };
    const found = reading({ ...list, stage: "extract" });
    expect(progressText(found)).toBe("Reading invoice 1,201 of 2,000");
    rerender(<PageMarks document={found} />);
    const bar = screen.getByRole("progressbar", { name: "Invoices read" });
    expect(bar).toHaveAttribute("aria-valuenow", "1200");
    expect(bar).toHaveAttribute("aria-valuemax", "2000");
  });

  it("says when it is another file's turn", () => {
    expect(progressText(aDocument({ status: "queued", stage: null }))).toBe("Waiting");
    expect(progressText(reading({ stage: "finish" }))).toBe("Checking the invoices");
  });
});
