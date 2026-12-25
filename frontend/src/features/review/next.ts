import type { InvoiceDetail } from "@/lib/api/types";
import { type Draft, type DraftLine, linesOf } from "./draft";
import { type Box, HEAD, LINE_FIELDS, TOTALS } from "./fields";
import { isOutdated, isUnsettled, lineOf } from "./look";

/** The boxes above the lines. The type of the document stands before the currency. */
const TOP: readonly string[] = [...HEAD.slice(0, -1), "document_type", ...HEAD.slice(-1)];

/** The next box with a problem that nobody has dealt with, from top to bottom. */
export function nextToCheck(
  invoice: InvoiceDetail,
  draft: Draft,
  after: string | null,
): string | null {
  const lines = linesOf(invoice, draft);
  const names = invoice.issues
    .filter((issue) => issue.severity !== "info" && !isOutdated(invoice, draft, issue))
    .map((issue) => issue.field && boxNow(lines, issue.field));
  for (const index of lines.keys()) {
    const unclear = LINE_FIELDS.filter((name) => isUnsettled(invoice, draft, index, name));
    names.push(...unclear.map((name) => `line_items.${index}.${name}`));
  }
  const start = after === null ? -1 : position(after);
  const open = names
    .filter((name) => name !== null)
    .filter((name) => position(name) > start)
    .sort((a, b) => position(a) - position(b));
  return open[0] ?? null;
}

/** A problem names a line by where it was when the invoice was saved. Null if it was removed. */
export function boxNow(lines: readonly DraftLine[], field: string): string | null {
  const line = lineOf(field);
  if (!line) return field;
  const index = lines.findIndex(({ from }) => from === line.index);
  if (index < 0) return null;
  return `line_items.${index}${line.column ? `.${line.column}` : ""}`;
}

function position(name: string): number {
  if (name.startsWith("line_items")) {
    const [, line = "0", field = ""] = name.split(".");
    return TOP.length + (Number(line) * 10 + placeIn(LINE_FIELDS, field) + 1) / 1e6;
  }
  const atTop = TOP.indexOf(name);
  return atTop >= 0 ? atTop : TOP.length + 1 + placeIn(TOTALS, name);
}

function placeIn(names: readonly Box[], name: string): number {
  return names.indexOf(name as Box);
}
