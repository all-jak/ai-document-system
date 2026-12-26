import type { Mark } from "@/features/pages/mark";
import { labelOf } from "@/features/review/boxes";
import { EMPTY } from "@/features/review/draft";
import { evidenceOf, LABELS, lineOf } from "@/features/review/look";
import type {
  ComparisonDetail,
  Difference,
  FieldName,
  InvoiceDetail,
  Pair,
  PairStatus,
} from "@/lib/api/types";
import { negate, sameValue, subtract } from "@/lib/decimal";
import { amount, count, day, listing, number } from "@/lib/format";

/** What a comparison found, in the words and places of the invoices. */

export type Files = ComparisonDetail["left"];
export type Summary = ComparisonDetail["summary"];
type Counts = Pick<Summary, PairStatus>;

/** The values that every pair is compared by, in the order they are looked at. */
export const COMPARED = [
  "invoice_number",
  "invoice_date",
  "supplier_name",
  "customer_name",
  "currency",
  "subtotal",
  "tax",
  "total",
] as const satisfies readonly FieldName[];

export function sideName(files: Files): string {
  const [first] = files;
  if (!first) return "No file";
  const others = files.length - 1;
  return others ? `${first.filename} and ${number(others)} more` : first.filename;
}

export type Shown = PairStatus | "all";

const TELLING = ["mismatched", "left_only", "right_only"] as const;

export function statusIn(address: string | null): PairStatus | null {
  return ([...TELLING, "matched"] as const).find((status) => status === address) ?? null;
}

/** Which pairs to list: those asked for if there are any, else what is wrong. */
export function shownIn(wanted: string | null, counts: Counts): Shown {
  if (wanted === "all") return "all";
  const status = statusIn(wanted);
  if (status && counts[status] > 0) return status;
  return TELLING.find((telling) => counts[telling] > 0) ?? "all";
}

export function verdict({ matched, mismatched, left_only, right_only }: Counts): string {
  const alone = left_only + right_only;
  const wrong = [
    mismatched > 0 && `${count(mismatched, "invoice")} ${mismatched === 1 ? "differs" : "differ"}`,
    alone > 0 &&
      `${mismatched > 0 ? number(alone) : count(alone, "invoice")} ${alone === 1 ? "is" : "are"} only on one side`,
  ].filter(Boolean);
  if (!wrong.length) {
    return matched === 1
      ? "The invoice is equal on both sides."
      : `All ${number(matched)} invoices are equal on both sides.`;
  }
  const others = { 0: "None are equal.", 1: "The other one is equal." }[matched];
  return `${wrong.join(" and ")}. ${others ?? `The other ${number(matched)} are equal.`}`;
}

export type Total = {
  /** Null for the invoices that name none. */
  currency: string | null;
  left: string | null;
  right: string | null;
  delta: string;
};

const NO_CURRENCY = "unknown";

/** What both sides add up to, the currencies that differ first. */
export function totalsOf({
  left_total: ours,
  right_total: theirs,
}: Pick<Summary, "left_total" | "right_total">): Total[] {
  const currencies = [...new Set([...Object.keys(ours), ...Object.keys(theirs)])].sort();
  const totals = currencies.map((currency) => {
    const [left = null, right = null] = [ours[currency], theirs[currency]];
    const delta = subtract(right ?? "0", left ?? "0");
    return { currency: currency === NO_CURRENCY ? null : currency, left, right, delta };
  });
  return [
    ...totals.filter(({ delta }) => delta !== "0"),
    ...totals.filter(({ delta }) => delta === "0"),
  ];
}

/** Says which of the totals are equal. Null if none are. */
export function agreement(totals: readonly Total[]): string | null {
  const equal = totals.filter(({ delta }) => delta === "0").map(({ currency }) => currency);
  const named = equal.filter((currency) => currency !== null);
  const parts = [
    named.length > 0 && `in ${listing(named)}`,
    named.length < equal.length && "without a currency",
  ].filter(Boolean);
  return parts.length ? `The totals ${parts.join(" and ")} are equal.` : null;
}

// --- One pair ---------------------------------------------------------------------

/** What to show side by side: every difference, or else at least what both come to. */
export function rowsOf({ differences, left, right }: Pair): Difference[] {
  if (differences.length) return differences;
  const [ours, theirs] = [left?.total ?? null, right?.total ?? null];
  return [{ field: "total", left: ours, right: theirs, delta: null, right_field: null }];
}

/** What was found to be the same on both sides. */
export function equalIn({ status, differences, not_compared }: Pair): {
  fields: FieldName[];
  lines: boolean;
} {
  if (status === "left_only" || status === "right_only") return { fields: [], lines: false };
  const others = new Set([...differences.map(({ field }) => markOf(field)), ...not_compared]);
  return {
    fields: COMPARED.filter((name) => !others.has(name)),
    lines: ![...others].some((name) => name.startsWith("line_items")),
  };
}

// --- One difference ---------------------------------------------------------------

export type Where = Pick<Difference, "field"> & Partial<Pick<Difference, "right_field">>;

const ONLY_RIGHT = "line_items.right.";
/** The subtotal after discount and shipping, which is what a ledger books. */
const NET = "net_amount";

export function labelFor(field: string): string {
  if (field === NET) return "Net amount";
  return labelOf(field.replace(ONLY_RIGHT, "line_items."));
}

/** The names of the marks on the left and on the right page. A line may be on one side only. */
export function placesOf({ field, right_field }: Where): [string | null, string | null] {
  if (field.startsWith(ONLY_RIGHT)) return [null, field.replace(ONLY_RIGHT, "line_items.")];
  const left = markOf(field);
  const alone = lineOf(field)?.column === null;
  return [left, alone ? null : markOf(right_field ?? field)];
}

/** Lines are marked as a whole, and a net amount where it starts from. */
function markOf(field: string): string {
  if (field === NET) return "subtotal";
  const line = lineOf(field);
  return line ? `line_items.${line.index}` : field;
}

const AMOUNTS = /^(subtotal|net_amount|tax|total)$|\.(unit_price|amount)$/;

/** A value the way it is written everywhere else. */
export function written(field: string, value: string, currency: string | null): string {
  if (AMOUNTS.test(field)) return amount(value, currency);
  return field === "invoice_date" ? day(value) : value;
}

/** How much more or less there is on the right, always with its sign. */
export function gapOf(field: string, delta: string, currency: string | null): string {
  const text = written(field, delta, currency).replace("-", "−");
  return text.startsWith("−") ? text : `+${text}`;
}

export type Parts = [start: string, middle: string, end: string];

/** Splits two texts into the same start, what is different, and the same end. */
export function apart(one: string, other: string): [Parts, Parts] {
  const [a, b] = [[...one], [...other]];
  const shorter = Math.min(a.length, b.length);
  let start = 0;
  while (start < shorter && a[start] === b[start]) start += 1;
  let end = 0;
  while (end < shorter - start && a[a.length - 1 - end] === b[b.length - 1 - end]) end += 1;
  const split = (text: string[]): Parts => [
    text.slice(0, start).join(""),
    text.slice(start, text.length - end).join(""),
    text.slice(text.length - end).join(""),
  ];
  return [split(a), split(b)];
}

/** What both sides say, split where they differ. Null for a side that has nothing there. */
export function saidBy(
  { field, left, right }: Pick<Difference, "field" | "left" | "right">,
  [ours, theirs]: readonly [string | null, string | null],
): [Parts | null, Parts | null] {
  if (left !== null && right !== null) {
    return apart(written(field, left, ours), written(field, right, theirs));
  }
  // A line that only one side has comes with its description, if there is any.
  const [here, there] = placesOf({ field });
  const line = lineOf(field) !== null || !here;
  const whole = (value: string | null, currency: string | null): Parts | null => {
    if (value === null) return line ? ["No description", "", ""] : null;
    return [written(field, value, currency), "", ""];
  };
  return [here ? whole(left, ours) : null, there ? whole(right, theirs) : null];
}

/**
 * What somebody has changed a value to after it was compared, or null if it is still the same.
 * Lines aren't followed, because others may have come before them.
 */
export function changedTo(
  invoice: InvoiceDetail | undefined,
  field: string,
  then: string | null,
): string | null {
  if (!invoice?.fields[field as FieldName]) return null;
  const now = asCompared(invoice, field as FieldName);
  const same = AMOUNTS.test(field) ? sameValue(now, then) : now === then;
  if (same) return null;
  return now === null ? "empty" : written(field, now, invoice.currency);
}

/** The amounts of a credit note count as negative, whether it prints a minus or not. */
function asCompared({ document_type, fields }: InvoiceDetail, name: FieldName): string | null {
  const { value } = fields[name];
  const isGivenBack = document_type === "credit_note" && AMOUNTS.test(name);
  return isGivenBack && value !== null && !value.startsWith("-") ? negate(value) : value;
}

/** Where the compared values are on the page, and which of them differ. */
export function marksOn(invoice: InvoiceDetail, differing: readonly string[]): Mark[] {
  const lines = differing.filter((name) => lineOf(name));
  return [...COMPARED, ...new Set(lines)].flatMap((name) => {
    const evidence = evidenceOf(invoice, EMPTY, name);
    if (!evidence) return [];
    const { page, box = null, cell = null } = evidence;
    const look = differing.includes(name) ? "wrong" : "read";
    return [{ name, label: LABELS[name as FieldName] ?? labelOf(name), look, page, box, cell }];
  });
}
