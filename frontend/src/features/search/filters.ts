import { INVOICE_STATUS } from "@/components/status";
import type { InvoiceFilters } from "@/lib/api/queries";
import { subtract } from "@/lib/decimal";
import { TYPES } from "@/lib/kind";
import { MONEY, readNumber } from "@/lib/values";

/** The boxes of the filter slip, by their names in the address. */
export const FILTERS = [
  "supplier",
  "from",
  "to",
  "least",
  "most",
  "currency",
  "state",
  "type",
] as const;
export type FilterName = (typeof FILTERS)[number];
/** What is wrong with a box, in a sentence. */
export type Troubles = Partial<Record<FilterName, string>>;

/** The address keeps what was typed. This is what it means. */
export function filtersIn(params: URLSearchParams): {
  filters: InvoiceFilters;
  troubles: Troubles;
} {
  const troubles: Troubles = {};
  const text = (name: FilterName) => params.get(name)?.trim() || undefined;

  function amount(name: "least" | "most"): string | undefined {
    const typed = text(name);
    if (!typed) return undefined;
    const read = readNumber(typed, MONEY);
    if (read && "number" in read) return read.number;
    troubles[name] = `“${typed}” is not an amount, so this box is ignored.`;
    return undefined;
  }

  const filters: InvoiceFilters = {
    supplier: text("supplier"),
    date_from: matching(text("from"), /^\d{4}-\d{2}-\d{2}$/),
    date_to: matching(text("to"), /^\d{4}-\d{2}-\d{2}$/),
    total_min: amount("least"),
    total_max: amount("most"),
    currency: matching(text("currency"), /^[A-Z]{3}$/),
    status: oneOf(INVOICE_STATUS, text("state")),
    document_type: oneOf(TYPES, text("type")),
  };
  const { date_from: first, date_to: last, total_min: least, total_max: most } = filters;
  if (first && last && last < first) {
    troubles.to = "The last date is before the first one, so nothing can match.";
  }
  if (least && most && subtract(String(most), String(least)).startsWith("-")) {
    troubles.most = "The largest total is below the smallest one, so nothing can match.";
  }
  return { filters, troubles };
}

function matching(text: string | undefined, form: RegExp): string | undefined {
  return text && form.test(text) ? text : undefined;
}

function oneOf<T extends string>(
  known: Record<T, unknown>,
  text: string | undefined,
): T | undefined {
  return text && Object.hasOwn(known, text) ? (text as T) : undefined;
}
