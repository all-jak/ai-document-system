import type { Look, Mark } from "@/features/pages/mark";
import type { Evidence, FieldName, InvoiceDetail, Issue } from "@/lib/api/types";
import { type Draft, isUnclear, linesOf, originOf } from "./draft";
import { HEAD, LINE_FIELDS, type LineField, TOTALS } from "./fields";

export const LABELS: Record<FieldName, string> = {
  supplier_name: "Supplier",
  customer_name: "Customer",
  invoice_number: "Invoice number",
  invoice_date: "Invoice date",
  currency: "Currency",
  subtotal: "Subtotal",
  discount: "Discount",
  shipping: "Shipping & other",
  tax: "Tax",
  total: "Total",
};

/** Problems that compare a value with something else. The others doubt the value itself. */
const CONTRADICTIONS = new Set([
  "line_amount_mismatch",
  "line_sum_mismatch",
  "total_mismatch",
  "tax_mismatch",
  "duplicate_invoice",
]);

/** How a problem is marked in the list, which is how its box is marked too. */
export function inkOf({ code, severity }: Issue): "wrong" | "look" | "info" {
  if (severity === "info") return "info";
  return CONTRADICTIONS.has(code) ? "wrong" : "look";
}

/** What a problem is about, if that is more than the value at which it is reported. */
const COMPARED: Readonly<Record<string, readonly FieldName[]>> = {
  line_sum_mismatch: TOTALS,
  total_mismatch: TOTALS,
  tax_mismatch: TOTALS,
  low_tax: TOTALS,
  unusual_tax: TOTALS,
  duplicate_invoice: ["supplier_name", "invoice_number", "invoice_date", "total"],
  possible_duplicate: ["supplier_name", "invoice_number", "invoice_date", "total"],
  same_company: ["supplier_name", "customer_name"],
};

/** Reported at one of the totals, but any line can be the reason. */
const ABOUT_LINES = new Set(["line_sum_mismatch", "tax_mismatch", "low_tax"]);

/** Reported once for all the lines, at the first value of a line that was hard to read. */
const UNCLEAR = "uncertain_value";

/** The lines of the draft with a value that was hard to read and that nobody settled yet. */
export function unclearLines(invoice: InvoiceDetail, draft: Draft): number[] {
  return [...linesOf(invoice, draft).keys()].filter((index) =>
    LINE_FIELDS.some((name) => isUnsettled(invoice, draft, index, name)),
  );
}

export function isUnsettled(
  invoice: InvoiceDetail,
  draft: Draft,
  index: number,
  name: LineField,
): boolean {
  const line = linesOf(invoice, draft)[index];
  if (!line || line.from === null || line.typed[name] !== undefined) return false;
  const was = invoice.line_items[line.from];
  return isUnclear(was, name) && !draft.confirmed.includes(originOf(line.from, name));
}

/** Whether a problem may be gone, because something that it is about was changed since. */
export function isOutdated(invoice: InvoiceDetail, draft: Draft, issue: Issue): boolean {
  const { code, field } = issue;
  if (!field) return false;
  if (field === "document_type") return draft.kind !== null;
  const line = lineOf(field);
  if (line && code === UNCLEAR) return !unclearLines(invoice, draft).length;
  if (line) return hasNewNumbers(draft, line.index);
  if (draft.confirmed.includes(field as FieldName)) return true;
  if (draft.lines && (field === "line_items" || ABOUT_LINES.has(code))) return true;
  return (COMPARED[code] ?? [field as FieldName]).some((name) => name in draft.fields);
}

function hasNewNumbers(draft: Draft, index: number): boolean {
  if (!draft.lines) return false;
  const now = draft.lines.find((line) => line.from === index);
  return !now || Object.keys(now.typed).some((name) => name !== "description");
}

function fromIssues(
  invoice: InvoiceDetail,
  draft: Draft,
  isHere: (field: string) => boolean,
): Look | null {
  const issues = invoice.issues.filter(
    (issue) =>
      issue.severity !== "info" &&
      issue.field !== null &&
      // Which values of a line are unclear, the line says itself.
      !(issue.code === UNCLEAR && isLineName(issue.field)) &&
      isHere(issue.field) &&
      !isOutdated(invoice, draft, issue),
  );
  if (!issues.length) return null;
  return issues.some((issue) => CONTRADICTIONS.has(issue.code)) ? "wrong" : "look";
}

export function isLineName(name: string): boolean {
  return name.startsWith("line_items");
}

/** "line_items.2.amount" is the amount of the third line. */
export function lineOf(name: string): { index: number; column: string | null } | null {
  const [table, index, column] = name.split(".");
  return table === "line_items" && index !== undefined
    ? { index: Number(index), column: column ?? null }
    : null;
}

export function lookOf(invoice: InvoiceDetail, draft: Draft, name: string): Look {
  const line = lineOf(name);
  if (line) return lookOfLine(invoice, draft, line.index, line.column);
  const doubted = fromIssues(invoice, draft, (where) => where === name);
  if (name === "document_type") return draft.kind ? "person" : (doubted ?? "read");
  const field = invoice.fields[name as FieldName];
  if (draft.fields[name as FieldName] !== undefined) return "person";
  if (draft.confirmed.includes(name as FieldName)) return "person";
  if (doubted) return doubted;
  if (field.status === "corrected") return "person";
  if (["uncertain", "invalid", "rejected"].includes(field.status)) return "look";
  return field.value === null ? "empty" : "read";
}

function lookOfLine(
  invoice: InvoiceDetail,
  draft: Draft,
  index: number,
  column: string | null,
): Look {
  const line = linesOf(invoice, draft)[index];
  if (!line || line.from === null) return "person";
  const was = invoice.line_items[line.from];
  const columns = LINE_FIELDS.filter((each) => column === null || each === column);
  if (columns.some((each) => line.typed[each] !== undefined)) return "person";
  const start = `line_items.${line.from}.`;
  const isHere = (where: string) => (column ? where === start + column : where.startsWith(start));
  const doubted = fromIssues(invoice, draft, isHere);
  if (doubted) return doubted;
  if (columns.some((each) => isUnsettled(invoice, draft, index, each))) return "look";
  return columns.some((each) => was?.status[each]) ? "person" : "read";
}

export function evidenceOf(invoice: InvoiceDetail, draft: Draft, name: string): Evidence | null {
  const line = lineOf(name);
  if (!line) return invoice.fields[name as FieldName]?.evidence ?? null;
  const from = linesOf(invoice, draft)[line.index]?.from ?? null;
  return from === null ? null : (invoice.line_items[from]?.evidence ?? null);
}

/** What to say about a value besides the value. */
export function noteOn(
  invoice: InvoiceDetail,
  name: FieldName,
): { text: string; quote?: string } | null {
  const { status, note, evidence } = invoice.fields[name];
  if (status === "invalid" && evidence) return { text: "Printed as", quote: evidence.quote };
  if (status === "rejected" && note) return { text: "Not on the page:", quote: note };
  if (status === "uncertain" && note) return { text: note };
  return null;
}

/** Every value that was found in the file, with its place. */
export function marksOf(invoice: InvoiceDetail, draft: Draft): Mark[] {
  const marks: Mark[] = [];
  const add = (name: string, label: string) => {
    const evidence = evidenceOf(invoice, draft, name);
    if (!evidence) return;
    const { page, box = null, cell = null } = evidence;
    const look = lookOf(invoice, draft, name);
    if (box || cell) marks.push({ name, label, look, page, box, cell });
  };
  for (const name of [...HEAD, ...TOTALS]) add(name, LABELS[name]);
  for (const index of linesOf(invoice, draft).keys()) {
    add(`line_items.${index}`, `Line ${index + 1}`);
  }
  return marks;
}
