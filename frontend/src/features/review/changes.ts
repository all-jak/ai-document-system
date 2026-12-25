import type { DocumentType, FieldName, Step } from "@/lib/api/types";
import { count } from "@/lib/format";
import { TYPES } from "@/lib/kind";
import { labelOf } from "./boxes";
import { LINE_FIELDS, type LineField } from "./fields";
import { LABELS } from "./look";
import { isSame, shown } from "./reading";

/** What became of one value. Without `from` it is new, and without `to` it is gone. */
export type Became = { label: string; from: string | null; to: string | null };

/** A line as the history has it, with the place it had before. */
type Line = Partial<Record<LineField, string | null>> & { was?: number | null };

/** What somebody changed, value by value. */
export function changesOf(changes: Step["changes"], currency: string | null): Became[] {
  return changes.flatMap(({ field, old, new: now }) =>
    field === "line_items"
      ? ofLines(old as Line[], now as Line[], currency)
      : {
          label: labelOf(field),
          from: written(field, old, currency),
          to: written(field, now, currency),
        },
  );
}

/** They are kept as whole lists, before and after. */
function ofLines(old: Line[], now: Line[], currency: string | null): Became[] {
  const all: Became[] = [];
  const still = new Set<number>();
  for (const [index, line] of now.entries()) {
    const before = typeof line.was === "number" ? old[line.was] : undefined;
    if (!before) {
      all.push({ label: labelOf(`line_items.${index}`), from: null, to: whole(line, currency) });
      continue;
    }
    still.add(line.was as number);
    for (const column of LINE_FIELDS) {
      const [from, to] = [before[column] ?? null, line[column] ?? null];
      if (isSame(column, from, to)) continue;
      all.push({
        label: labelOf(`line_items.${index}.${column}`),
        from: from && shown(column, from, currency),
        to: to && shown(column, to, currency),
      });
    }
  }
  for (const [index, line] of old.entries()) {
    if (still.has(index)) continue;
    all.push({ label: labelOf(`line_items.${index}`), from: whole(line, currency), to: null });
  }
  const lines = count(now.length, "line");
  return all.length ? all : [{ label: labelOf("line_items"), from: lines, to: lines }];
}

/** Enough of a line to know which one it was. */
function whole({ description, amount }: Line, currency: string | null): string {
  const money = amount && shown("amount", amount, currency);
  return [description, money].filter(Boolean).join(", ") || "An empty line";
}

function written(field: string, value: unknown, currency: string | null): string | null {
  if (value === null || value === undefined || value === "") return null;
  if (field === "document_type") return TYPES[value as DocumentType] ?? String(value);
  return field in LABELS ? shown(field as FieldName, String(value), currency) : String(value);
}
