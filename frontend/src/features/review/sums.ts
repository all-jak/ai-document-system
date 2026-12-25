import type { DocumentType } from "@/lib/api/types";
import { add, negate, subtract } from "@/lib/decimal";

const CHARGES = ["discount", "shipping"] as const;

type Printed = "subtotal" | (typeof CHARGES)[number] | "tax";
export type Part = "lines" | Printed;

export type Amounts = { lines: readonly (string | null)[] } & Record<
  Printed | "total",
  string | null
>;

/** The lines as their sum, if every one of them has an amount. */
type Values = Record<Part | "total", string | null>;

/** A sum, and the amount on the page that it has to agree with. */
export type Check = {
  field: "subtotal" | "total";
  parts: Part[];
  sum: string;
  /** That amount, with the sign that it was compared with. */
  printed: string | null;
  /** The prices have the tax in them, so it isn't added. */
  taxIncluded: boolean;
};

/**
 * What the subtotal and the total are compared with. Some invoices print the subtotal after the
 * discount or with the shipping in it, and some prices include the tax. The way of reading them
 * that leaves the least unexplained is the one to show.
 */
export function checksOf(amounts: Amounts, kind: DocumentType): Check[] {
  const discount = amounts.discount === null ? null : negate(sizeOf(amounts.discount));
  const values: Values = { ...amounts, lines: sumOfLines(amounts.lines), discount };
  const readings = readingsOf(values, kind);
  if (kind === "credit_note") readings.push(...readingsOf(bySize(values), kind));
  return readings
    .reduce((best, reading) => (unexplained(reading) < unexplained(best) ? reading : best))
    .filter(saysSomething);
}

/**
 * The title of a credit note says already that money goes back. So some print a minus everywhere,
 * some only in front of the total, and some not at all.
 */
function bySize(values: Values): Values {
  const { shipping } = values;
  const isTurned = (values.subtotal ?? values.lines)?.startsWith("-");
  return {
    ...values,
    lines: values.lines && sizeOf(values.lines),
    subtotal: values.subtotal && sizeOf(values.subtotal),
    shipping: isTurned && shipping !== null ? negate(shipping) : shipping,
    tax: values.tax && sizeOf(values.tax),
    total: values.total && sizeOf(values.total),
  };
}

const sizeOf = (value: string) => (value.startsWith("-") ? negate(value) : value);

/** Every way in which the amounts may belong together. */
function readingsOf(values: Values, kind: DocumentType): Check[][] {
  const known = (parts: Part[]) => parts.filter((part) => values[part] !== null);
  const check = (field: Check["field"], parts: Part[], taxIncluded = false): Check => ({
    field,
    parts: known(parts),
    sum: add(...known(parts).map((part) => values[part] as string)),
    printed: values[field],
    taxIncluded: taxIncluded && values.tax !== null,
  });
  return subtotals(known([...CHARGES])).flatMap(({ inside, added }) => {
    const lines = check("subtotal", ["lines", ...inside]);
    const total = check("total", ["subtotal", ...added, "tax"]);
    const linesWithTax = check("total", ["lines", ...CHARGES], true);
    if (values.subtotal === null) {
      return [[check("total", ["lines", ...CHARGES, "tax"])], [linesWithTax]];
    }
    return [
      [lines, total],
      [linesWithTax, total],
      ...(kind === "receipt" ? [[lines, check("total", ["subtotal", ...added], true)]] : []),
    ];
  });
}

const unexplained = (checks: Check[]) =>
  checks.filter((one) => saysSomething(one) && isOff(one)).length;

/** What the lines come to, once every one of them has an amount. */
function sumOfLines(amounts: Amounts["lines"]): string | null {
  const known = amounts.filter((amount) => amount !== null);
  return known.length && known.length === amounts.length ? add(...known) : null;
}

/** Which charges the subtotal may already have in it, and which are added after it. */
function subtotals(charges: Part[]): { inside: Part[]; added: Part[] }[] {
  const some = [[], ...charges.map((charge) => [charge]), ...(charges[1] ? [charges] : [])];
  return some.map((inside: Part[]) => ({
    inside,
    added: charges.filter((charge) => !inside.includes(charge)),
  }));
}

/** An amount on its own is not a sum, unless it is the one that the lines come to. */
function saysSomething({ parts, taxIncluded }: Check): boolean {
  return parts[0] === "lines" || (parts[0] === "subtotal" && (parts.length > 1 || taxIncluded));
}

/** A cent or two is rounding. */
function isOff({ printed, sum }: Check): boolean {
  return printed !== null && Math.abs(Number(subtract(printed, sum))) > 0.02;
}
