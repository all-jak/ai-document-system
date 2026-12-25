import type { InvoiceDetail } from "@/lib/api/types";
import { isDecimal, sameValue } from "@/lib/decimal";
import { amount, day, placesOf, quantity, rate } from "@/lib/format";
import { type Marks, MONEY, RATE, readDate, readNumber, UNCLEAR } from "@/lib/values";
import { type Box, TOTALS } from "./fields";

/** How the boxes write the values of an invoice, and what they take for a value. */

export type Reading = { value: string | null } | { problem: string; either?: [string, string] };

export type Context = {
  currency: string | null;
  /** What separates the decimals, if the text was taken from a page on which that is known. */
  decimal?: "." | "," | null;
};

type Kind = "words" | "code" | "day" | "money" | "price" | "quantity" | "rate";

const KINDS: Record<Box, Kind> = {
  supplier_name: "words",
  customer_name: "words",
  invoice_number: "words",
  invoice_date: "day",
  currency: "code",
  description: "words",
  quantity: "quantity",
  unit_price: "price",
  discount_rate: "rate",
  tax_rate: "rate",
  amount: "money",
  subtotal: "money",
  discount: "money",
  shipping: "money",
  tax: "money",
  total: "money",
};

const EXPECTED = {
  day: "Type a date such as 3 Apr 2026.",
  money: "Type an amount such as 1,234.50.",
  price: "Type an amount such as 1,234.50.",
  quantity: "Type a number.",
  rate: "Type a percentage such as 19.",
};

export function shown(name: Box, value: string | null, currency: string | null): string {
  if (value === null) return "";
  switch (KINDS[name]) {
    case "day":
      return day(value);
    case "money":
    case "price":
      return amount(value, currency);
    case "quantity":
      return quantity(value);
    case "rate":
      return rate(value);
    default:
      return value;
  }
}

export function read(name: Box, typed: string, context: Context): Reading {
  const text = typed.trim().replaceAll(/\s+/g, " ");
  const kind = KINDS[name];
  if (!text) return { value: null };
  if (kind === "words") return { value: text };
  if (kind === "code") return { value: text.toUpperCase() };
  const problem = EXPECTED[kind];
  if (kind === "day") {
    const date = readDate(text);
    if (!date) return { problem };
    return "date" in date
      ? { value: date.date }
      : { problem: "Which day is meant?", either: date.either };
  }
  if (kind !== "rate" && text.includes("%")) return { problem };
  const number = readNumber(text, marksOf(kind, context));
  if (!number) return { problem };
  return "number" in number
    ? { value: number.number }
    : { problem: "Which number is meant?", either: number.either };
}

/** Whether two values of a box are the same one. */
export function isSame(name: Box, a: string | null, b: string | null): boolean {
  return ["words", "code", "day"].includes(KINDS[name]) ? a === b : sameValue(a, b);
}

/** What "1.234" is: that depends on what it is an amount of. */
function marksOf(kind: "money" | "price" | "quantity" | "rate", context: Context): Marks {
  if (kind === "rate") return RATE;
  const places = kind === "quantity" ? null : placesOf(context.currency);
  // Nobody charges a thousandth of a cent, but petrol is sold at 1.799 a litre.
  if (places === 0 || (kind === "money" && places !== 3)) return MONEY;
  if (context.decimal) {
    return context.decimal === "."
      ? { ".": "decimals", ",": "thousands" }
      : { ".": "thousands", ",": "decimals" };
  }
  // The boxes themselves write a point before the three decimals of a dinar.
  return places === 3 ? { ".": "decimals", ",": "unclear" } : UNCLEAR;
}

/** What separates the decimals on the pages of an invoice, as far as its amounts tell. */
export function decimalMarkOf(invoice: InvoiceDetail): "." | "," | null {
  const found = new Set<"." | ",">();
  for (const name of TOTALS) {
    const { value, evidence } = invoice.fields[name];
    const digits = evidence?.quote.replaceAll(/[\s'’]/g, "").match(/\d(?:[\d.,]*\d)?/)?.[0];
    if (value === null || !digits) continue;
    const size = value.replace("-", "");
    const fits = MARKS.filter((mark) => sameValue(size, withDecimals(digits, mark)));
    if (fits[0] && !fits[1]) found.add(fits[0]);
  }
  const [mark, another] = found;
  return mark && !another ? mark : null;
}

const MARKS = [".", ","] as const;

/** "1.234,50" with a decimal comma is 1234.50, and with a decimal point it is no number. */
function withDecimals(digits: string, mark: "." | ","): string | null {
  const plain = digits.replaceAll(mark === "." ? "," : ".", "").replace(mark, ".");
  return isDecimal(plain) ? plain : null;
}
