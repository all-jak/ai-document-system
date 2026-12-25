import type { FieldName } from "@/lib/api/types";
import type { LineField } from "./fields";
import { isLineName, LABELS, lineOf } from "./look";

/** The boxes of the form: what they are called, and how to get to them. */

export const COLUMNS: Record<LineField, string> = {
  description: "Description",
  quantity: "Quantity",
  unit_price: "Unit price",
  discount_rate: "Discount %",
  discount: "Discount",
  tax_rate: "Tax %",
  tax: "Tax",
  amount: "Amount",
};

export function boxId(name: string): string {
  return `box-${name}`;
}

/** Whether there is a place on the form where something can be said about it. */
export function isBox(name: string): boolean {
  return name in LABELS || name === "document_type" || isLineName(name);
}

/** Whether it is chosen from a list, so that nothing on the page can be put there. */
export function isChosen(name: string): boolean {
  return name === "currency" || name === "document_type";
}

/** "Total", or "Line 2, amount". */
export function labelOf(name: string): string {
  if (name === "document_type") return "Type";
  const line = lineOf(name);
  if (!line) return LABELS[name as FieldName] ?? "Line items";
  const column = COLUMNS[line.column as LineField]?.toLowerCase();
  return `Line ${line.index + 1}${column ? `, ${column}` : ""}`;
}

/** Back into a box after a button was pressed. Not on a phone, which would open its keyboard. */
export function returnTo(name: string): boolean {
  return !matchMedia("(pointer: coarse)").matches && goTo(name);
}

/** Puts the cursor into a box and selects what is in it, ready to be typed over. */
export function goTo(name: string): boolean {
  const line = lineOf(name);
  const box = document.getElementById(boxId(line && !line.column ? `${name}.amount` : name));
  if (!box) return false;
  box.focus();
  if (box instanceof HTMLInputElement) box.select();
  return true;
}
