import type { FieldName } from "@/lib/api/types";

/** The values of an invoice, in the order in which the form has them from top to bottom. */

export const HEAD = [
  "supplier_name",
  "customer_name",
  "invoice_number",
  "invoice_date",
  "currency",
] as const satisfies readonly FieldName[];

export const LINE_FIELDS = [
  "description",
  "quantity",
  "unit_price",
  "discount_rate",
  "discount",
  "tax_rate",
  "tax",
  "amount",
] as const;

export const TOTALS = [
  "subtotal",
  "discount",
  "shipping",
  "tax",
  "total",
] as const satisfies readonly FieldName[];

export type LineField = (typeof LINE_FIELDS)[number];
export type Box = FieldName | LineField;

export function isTotal(name: FieldName): boolean {
  return (TOTALS as readonly FieldName[]).includes(name);
}
