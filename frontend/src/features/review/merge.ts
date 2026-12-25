import type { FieldName, InvoiceDetail, LineItem } from "@/lib/api/types";
import {
  cellOf,
  currencyOf,
  type Disputed,
  type Draft,
  type DraftLine,
  EMPTY,
  inCurrency,
  isUnclear,
  linesOf,
  type Origin,
  originOf,
  put,
  type Typed,
  withLines,
} from "./draft";
import { type Box, LINE_FIELDS, type LineField } from "./fields";
import { lookOf } from "./look";
import { isSame, read, shown } from "./reading";

/** What becomes of changes that aren't saved yet when the invoice itself is another one now. */

export type Sent = {
  draft: Draft;
  /** The lines in the order in which the invoice has them now, by their keys. */
  rows: readonly string[];
  before: InvoiceDetail;
  after: InvoiceDetail;
};

/** What is left once something was saved: what was typed or taken back since it was sent. */
export function afterSaving(draft: Draft, { draft: sent, rows, before, after }: Sent): Draft {
  const currency = currencyOf(before, draft);
  const left = <Name extends Box>(
    typed: Typed<Name>,
    then: Typed<Name>,
    was: (name: Name) => string | null,
    now: (name: Name) => string | null,
  ) => {
    let still = {} as Typed<Name>;
    for (const name of new Set([...Object.keys(typed), ...Object.keys(then)]) as Set<Name>) {
      if (typed[name] === then[name]) continue;
      const text = typed[name] ?? shown(name, was(name), currency);
      still = put(still, name, text, shown(name, now(name), currency));
    }
    return still;
  };

  const linesThen = new Map(linesOf(before, sent).map((line) => [line.key, line]));
  const places = new Map(rows.map((key, place) => [key, place]));
  const lines = linesOf(before, draft).map((line): DraftLine => {
    const from = places.get(line.key) ?? null;
    if (from === null) return { ...line, from };
    const typed = left(
      line.typed,
      linesThen.get(line.key)?.typed ?? {},
      (name) => (line.from === null ? null : (before.line_items[line.from]?.[name] ?? null)),
      (name) => after.line_items[from]?.[name] ?? null,
    );
    return { ...line, from, typed };
  });

  const wanted = draft.kind ?? before.document_type;
  const isWanted = wanted === after.document_type && !(draft.kind && isTypeInDoubt(after));
  const confirmed = draft.confirmed
    .filter((name) => !sent.confirmed.includes(name))
    .map((name) => {
      const cell = cellIn(name);
      if (!cell) return name;
      const line = linesOf(before, draft).find(({ from }) => from === cell.from);
      return originOf(places.get(line?.key ?? "") ?? null, cell.name);
    });
  const next: Draft = {
    ...EMPTY,
    kind: draft.kind === sent.kind || isWanted ? null : wanted,
    fields: left(
      draft.fields,
      sent.fields,
      (name) => before.fields[name].value,
      (name) => after.fields[name].value,
    ),
    confirmed: confirmed.filter((name) => isOpen(after, name)),
  };
  return inCurrency(currencyOf(after, next), currency, withLines(after, next, lines));
}

/** The same changes on an invoice that somebody else has changed in the meantime. */
export function carriedOver(draft: Draft, before: InvoiceDetail, after: InvoiceDetail): Draft {
  const currency = currencyOf(before, draft);
  const disputed = new Set<Disputed>(draft.disputed);

  /** What is still a change. If they changed the same thing in another way, it is disputed. */
  function mine<Name extends Box>(
    typed: Typed<Name>,
    was: (name: Name) => string | null,
    theirs: (name: Name) => string | null,
    called: (name: Name) => Disputed,
  ): Typed<Name> {
    let still = typed;
    for (const [name, text] of Object.entries(typed) as [Name, string][]) {
      if (isSame(name, was(name), theirs(name))) continue;
      const own = read(name, text, { currency });
      if ("value" in own && isSame(name, own.value, theirs(name))) {
        still = put(still, name, "", "");
        disputed.delete(called(name));
      } else {
        disputed.add(called(name));
      }
    }
    return still;
  }

  let kind = draft.kind;
  if (kind === before.document_type) {
    // It was found right, which counts only for what is still there and still in doubt.
    if (kind !== after.document_type || !isTypeInDoubt(after)) kind = null;
  } else if (kind && after.document_type !== before.document_type) {
    if (kind === after.document_type) kind = null;
    else disputed.add("document_type");
  }
  const fields = mine(
    draft.fields,
    (name) => before.fields[name].value,
    (name) => after.fields[name].value,
    (name) => name,
  );

  let { lines } = draft;
  const comparable = !lines || disputed.has("line_items") || areSameLines(lines, before, after);
  if (lines && comparable) {
    lines = lines.map((line) => {
      const { from } = line;
      if (from === null) return line;
      const typed = mine(
        line.typed,
        (name) => before.line_items[from]?.[name] ?? null,
        (name) => after.line_items[from]?.[name] ?? null,
        (name) => originOf(from, name),
      );
      return { ...line, typed };
    });
  } else if (lines) {
    lines = inFull(lines, draft, before, after);
    disputed.add("line_items");
  }

  const next: Draft = {
    kind,
    fields,
    confirmed: draft.confirmed.filter(
      (name) => (comparable || !cellIn(name)) && isOpen(after, name) && isUntouched(name),
    ),
    lines: null,
    disputed: [...disputed],
  };
  function isUntouched(name: FieldName | Origin): boolean {
    const cell = cellIn(name);
    return cell
      ? valueIn(before, cell) === valueIn(after, cell)
      : before.fields[name as FieldName].value === after.fields[name as FieldName].value;
  }
  const whole = lines ? withLines(after, next, [...lines]) : next;
  return inCurrency(currencyOf(after, whole), currency, whole);
}

/**
 * Whether the corrected lines are still the ones that were corrected. If another line stands in
 * the place of one, or one was changed that was removed here, only a person can tell what to do.
 */
function areSameLines(
  lines: readonly DraftLine[],
  before: InvoiceDetail,
  after: InvoiceDetail,
): boolean {
  if (before.line_items.length !== after.line_items.length) return false;
  const kept = new Map(lines.map((line) => [line.from, line]));
  return before.line_items.every((was, index) => {
    const now = after.line_items[index] as LineItem;
    const line = kept.get(index);
    if (!line) return contentOf(was) === contentOf(now);
    const isAlike = (names: readonly LineField[]) =>
      names.every((name) => isSame(name, was[name], now[name]));
    const [description, ...numbers] = LINE_FIELDS;
    return !Object.keys(line.typed).length || isAlike([description]) || isAlike(numbers);
  });
}

/** Lines that can't be compared cell by cell, on their own: as they are seen, not as they were. */
function inFull(
  lines: readonly DraftLine[],
  draft: Draft,
  before: InvoiceDetail,
  after: InvoiceDetail,
): DraftLine[] {
  const places = new Map<string, number[]>();
  for (const [index, line] of after.line_items.entries()) {
    const content = contentOf(line);
    places.set(content, [...(places.get(content) ?? []), index]);
  }
  return lines.map((line) => {
    const was = line.from === null ? undefined : before.line_items[line.from];
    const from = was ? places.get(contentOf(was))?.shift() : undefined;
    if (from !== undefined) return { ...line, from };
    const texts = LINE_FIELDS.map((name) => [name, cellOf(before, draft, line, name)] as const);
    return { ...line, from: null, typed: Object.fromEntries(texts.filter(([, text]) => text)) };
  });
}

function contentOf(line: LineItem): string {
  return JSON.stringify(LINE_FIELDS.map((name) => line[name]));
}

type Cell = { from: number; name: LineField };

/** "was 2 amount" is the amount of the third line. */
function cellIn(name: FieldName | Origin): Cell | null {
  const [, from, column] = /^was (-?\d+) (\w+)$/.exec(name) ?? [];
  return from && column ? { from: Number(from), name: column as LineField } : null;
}

function valueIn(invoice: InvoiceDetail, { from, name }: Cell): string | null {
  return invoice.line_items[from]?.[name] ?? null;
}

function isTypeInDoubt(invoice: InvoiceDetail): boolean {
  return lookOf(invoice, EMPTY, "document_type") === "look";
}

/** Whether there is still a doubt that somebody can settle by calling the value right. */
function isOpen(invoice: InvoiceDetail, name: FieldName | Origin): boolean {
  const cell = cellIn(name);
  if (cell) return isUnclear(invoice.line_items[cell.from], cell.name);
  const { value, status } = invoice.fields[name as FieldName];
  return value !== null && status !== "corrected";
}
