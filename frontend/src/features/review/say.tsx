import { CircleAlert, Highlighter, type LucideIcon, PenLine } from "lucide-react";
import type { Look } from "@/features/pages/mark";
import type { FieldName, InvoiceDetail } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import type { Draft } from "./draft";

const ICONS: Partial<Record<Look, LucideIcon>> = {
  person: PenLine,
  look: Highlighter,
  wrong: CircleAlert,
};

/** The state of a value in a word or two, beside the label of its box. */
export function Say({ box, text, look }: { box: string; text: string; look: Look }) {
  const Icon = ICONS[look];
  return (
    <span
      id={stateId(box)}
      className={cx(
        "flex min-w-0 items-center gap-1 whitespace-nowrap",
        look === "person" && "text-pen",
        look === "wrong" && "font-medium text-wrong",
        look === "look" && "font-medium text-print",
      )}
    >
      {Icon && <Icon aria-hidden size={12} strokeWidth={2.2} className="shrink-0" />}
      <span className="truncate">{text}</span>
    </span>
  );
}

const stateId = (box: string) => `${box}-state`;
export const noteId = (box: string) => `${box}-note`;

/** What is heard with a box: its state, if there is any, and then what stands below it. */
export function heardWith(
  box: string,
  { state, note }: { state: unknown; note: unknown },
): string | undefined {
  return [state && stateId(box), note && noteId(box)].filter(Boolean).join(" ") || undefined;
}

export function stateOf(
  invoice: InvoiceDetail,
  draft: Draft,
  name: FieldName,
  look: Look,
): string | null {
  if (draft.fields[name] !== undefined) return "Changed";
  if (draft.confirmed.includes(name)) return "Confirmed";
  if (look === "wrong") return name === "invoice_number" ? "Seen before" : "Doesn’t add up";
  const { status } = invoice.fields[name];
  if (look !== "look") return status === "corrected" ? "Corrected" : null;
  if (status === "missing") return "Missing";
  if (status === "invalid") return "Can’t be read";
  return status === "rejected" ? "Left empty" : "Check this";
}

export function stateOfType(invoice: InvoiceDetail, draft: Draft, look: Look): string | null {
  if (draft.kind) return draft.kind === invoice.document_type ? "Confirmed" : "Changed";
  return look === "look" ? "Check this" : null;
}
