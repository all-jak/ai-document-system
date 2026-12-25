import type { Document } from "@/lib/api/types";
import { count, number } from "@/lib/format";
import { isWorkbook } from "@/lib/kind";

const MOST_MARKS = 24;

type Read = Pick<
  Document,
  | "kind"
  | "status"
  | "stage"
  | "page_count"
  | "pages_done"
  | "pages_failed"
  | "invoices_expected"
  | "invoices_done"
>;

/** How far the reading has come: one mark for each page or invoice, or a strip for many. */
export function PageMarks({ document }: { document: Read }) {
  const text = progressText(document);
  const steps = stepsOf(document);
  if (!steps) return <span className="text-ink-strong">{text}</span>;
  const { label, all, done, failed } = steps;
  return (
    <span className="flex min-w-0 flex-col gap-1">
      <span className="whitespace-nowrap text-ink-strong figures">{text}</span>
      <span
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={all}
        aria-valuenow={done + failed}
        className="flex h-2 gap-px"
      >
        {all <= MOST_MARKS && !isWorkbook(document.kind) ? (
          Array.from({ length: all }, (_, index) => (
            <span
              // biome-ignore lint/suspicious/noArrayIndexKey: a mark is its place in the row
              key={index}
              className={`h-2 w-1.5 border ${mark(index, done, failed)}`}
            />
          ))
        ) : (
          <span className="flex w-36 border border-rule-strong bg-paper">
            <span className="bg-press" style={{ width: `${(done / all) * 100}%` }} />
            <span className="bg-wrong" style={{ width: `${(failed / all) * 100}%` }} />
          </span>
        )}
      </span>
    </span>
  );
}

function mark(index: number, done: number, failed: number): string {
  if (index < done) return "border-press bg-press";
  return index < done + failed ? "border-wrong bg-wrong" : "border-rule-strong bg-paper";
}

type Steps = { label: string; all: number; done: number; failed: number };

/** What there is to count: pages, and then invoices once it is known how many there are. */
function stepsOf(document: Read): Steps | null {
  const { kind, stage, page_count: pages, invoices_expected: invoices } = document;
  const printed = !isWorkbook(kind);
  const early = stage === "inspect" || stage === "read" || stage === "split";
  if (invoices && !early && !(printed && invoices === 1)) {
    return { label: "Invoices read", all: invoices, done: document.invoices_done, failed: 0 };
  }
  if (!printed || !pages) return null;
  const { pages_done: done, pages_failed: failed } = document;
  return { label: "Pages read", all: pages, done, failed };
}

export function progressText(document: Read): string {
  const { kind, status, stage, page_count: pages, pages_done, pages_failed } = document;
  if (status === "queued") return "Waiting";
  if (!pages || stage === "inspect") return "Opening the file";
  if (stage === "read") {
    if (kind === "spreadsheet") return "Reading the sheets";
    if (kind === "csv") return "Reading the rows";
    const next = Math.min(pages_done + pages_failed + 1, pages);
    return `Reading page ${number(next)} of ${number(pages)}`;
  }
  if (stage === "split") {
    return isWorkbook(kind)
      ? "Finding the invoices"
      : `Finding the invoices on ${count(pages, "page")}`;
  }
  if (stage !== "extract") return "Checking the invoices";
  const { invoices_expected: all, invoices_done: done } = document;
  if (!all) return "Reading the invoices";
  if (all === 1) return "Reading the invoice";
  return `Reading invoice ${number(Math.min(done + 1, all))} of ${number(all)}`;
}
