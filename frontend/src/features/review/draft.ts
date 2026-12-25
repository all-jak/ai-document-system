import type {
  Corrections,
  DocumentType,
  FieldName,
  InvoiceDetail,
  LineItem,
  NewLine,
} from "@/lib/api/types";
import { number } from "@/lib/format";
import { TYPES } from "@/lib/kind";
import { type Box, LINE_FIELDS, type LineField } from "./fields";
import { isSame, type Reading, read, shown } from "./reading";

/** What a person has changed on an invoice and not saved yet. What they left alone isn't in it. */
export type Draft = {
  /** What sort of document it is. The one that it was already if somebody has found that right. */
  readonly kind: DocumentType | null;
  /** What was typed, by box. */
  readonly fields: Typed<FieldName>;
  /** Uncertain values that were looked at and found right. */
  readonly confirmed: readonly (FieldName | Origin)[];
  /** The lines as they are now, or null as long as nobody changed, added or removed one. */
  readonly lines: readonly DraftLine[] | null;
  /** What somebody else has changed too, in another way, and what nobody has decided on yet. */
  readonly disputed: readonly Disputed[];
};

export type Disputed = FieldName | Origin | "document_type" | "line_items";
export type Typed<Name extends Box> = Readonly<Partial<Record<Name, string>>>;

export type DraftLine = {
  readonly key: string;
  /** Which line of the invoice this is, if it is not new. */
  readonly from: number | null;
  readonly typed: Typed<LineField>;
};

/** A value of a line of the invoice, wherever that line is in the draft. */
export type Origin = `was ${number} ${LineField}`;

export type Edit =
  | { type: "field"; name: FieldName; text: string }
  | { type: "leave"; name: FieldName }
  | { type: "undo"; name: FieldName }
  | { type: "confirm"; name: FieldName }
  | { type: "kind"; value: DocumentType }
  | { type: "confirm kind" }
  | { type: "line"; index: number; name: LineField; text: string }
  | { type: "leave line"; index: number; name: LineField }
  | { type: "undo cell"; index: number; name: LineField }
  | { type: "confirm cell"; index: number; name: LineField }
  | { type: "confirm lines" }
  | { type: "add line" }
  | { type: "remove line"; index: number }
  | { type: "restore lines" }
  | { type: "undo lines" }
  | { type: "insist"; on: Disputed }
  | { type: "discard" };

/** Why something can't be saved as it is, and what would settle that. */
export type Trouble = { problem: string; choices?: readonly Choice[] };
export type Choice = { text: string; step: Edit };

export const EMPTY: Draft = { kind: null, fields: {}, confirmed: [], lines: null, disputed: [] };

const untouched = new WeakMap<InvoiceDetail, readonly DraftLine[]>();

export function linesOf(invoice: InvoiceDetail, draft: Draft): readonly DraftLine[] {
  const known = draft.lines ?? untouched.get(invoice);
  if (known) return known;
  const lines = invoice.line_items.map((_, from) => asItWas(from));
  untouched.set(invoice, lines);
  return lines;
}

function asItWas(from: number): DraftLine {
  return { key: `was ${from}`, from, typed: {} };
}

/** The lines of the invoice that somebody has removed. */
export function removedLines(invoice: InvoiceDetail, draft: Draft): number[] {
  if (!draft.lines) return [];
  const left = new Set(draft.lines.map(({ from }) => from));
  return [...invoice.line_items.keys()].filter((from) => !left.has(from));
}

/** Where a removed line belongs: behind the last one that stood before it. */
export function placeFor(from: number, lines: readonly DraftLine[]): number {
  return lines.findLastIndex((line) => line.from !== null && line.from < from) + 1;
}

/** The currency in which the boxes write amounts and read them. */
export function currencyOf(invoice: InvoiceDetail, draft: Draft): string | null {
  const chosen = draft.fields.currency;
  return chosen === undefined ? invoice.currency : chosen || null;
}

export function textOf(invoice: InvoiceDetail, draft: Draft, name: FieldName): string {
  const first = invoice.fields[name].value;
  return draft.fields[name] ?? shown(name, first, currencyOf(invoice, draft));
}

export function cellOf(
  invoice: InvoiceDetail,
  draft: Draft,
  line: DraftLine,
  name: LineField,
): string {
  const first = valueAt(invoice, line, name);
  return line.typed[name] ?? shown(name, first, currencyOf(invoice, draft));
}

/** What the invoice has there, whatever was typed since. */
function valueAt(invoice: InvoiceDetail, line: DraftLine, name: LineField): string | null {
  return line.from === null ? null : (invoice.line_items[line.from]?.[name] ?? null);
}

export function originOf(from: number | null, name: LineField): Origin {
  return `was ${from ?? -1} ${name}`;
}

const UNCLEAR: ReadonlySet<string | undefined> = new Set(["uncertain", "invalid", "rejected"]);

/** Whether a value of a line was hard to read, can't be what is printed there or was withheld. */
export function isUnclear(line: LineItem | undefined, name: LineField): boolean {
  return UNCLEAR.has(line?.status[name]);
}

export function edit(invoice: InvoiceDetail, draft: Draft, step: Edit): Draft {
  const currency = currencyOf(invoice, draft);
  switch (step.type) {
    case "field": {
      const first = shown(step.name, invoice.fields[step.name].value, currency);
      const next = {
        ...draft,
        fields: put(draft.fields, step.name, step.text, first),
        confirmed: draft.confirmed.filter((name) => name !== step.name),
        disputed: step.text === first ? settled(draft, step.name) : draft.disputed,
      };
      return step.name === "currency"
        ? inCurrency(currencyOf(invoice, next), currency, next)
        : next;
    }
    case "leave": {
      const first = invoice.fields[step.name].value;
      const text = tidied(step.name, draft.fields[step.name], first, currency);
      return text === null ? draft : edit(invoice, draft, { ...step, type: "field", text });
    }
    case "undo": {
      const text = shown(step.name, invoice.fields[step.name].value, currency);
      return edit(invoice, draft, { ...step, type: "field", text });
    }
    case "confirm":
      return invoice.fields[step.name].value === null ? draft : confirming(draft, [step.name]);
    case "kind": {
      const same = step.value === invoice.document_type;
      const disputed = same ? settled(draft, "document_type") : draft.disputed;
      return { ...draft, kind: same ? null : step.value, disputed };
    }
    case "confirm kind":
      return { ...draft, kind: invoice.document_type };
    case "line": {
      const lines = linesOf(invoice, draft);
      const line = lines[step.index];
      if (!line) return draft;
      const first = shown(step.name, valueAt(invoice, line, step.name), currency);
      const changed = { ...line, typed: put(line.typed, step.name, step.text, first) };
      const origin = originOf(line.from, step.name);
      const next = {
        ...draft,
        confirmed: draft.confirmed.filter((name) => name !== origin),
        disputed: step.text === first ? settled(draft, origin) : draft.disputed,
      };
      return withLines(
        invoice,
        next,
        lines.map((other) => (other === line ? changed : other)),
      );
    }
    case "leave line": {
      const line = linesOf(invoice, draft)[step.index];
      if (!line) return draft;
      const first = valueAt(invoice, line, step.name);
      const text = tidied(step.name, line.typed[step.name], first, currency);
      return text === null ? draft : edit(invoice, draft, { ...step, type: "line", text });
    }
    case "undo cell": {
      const line = linesOf(invoice, draft)[step.index];
      if (!line) return draft;
      const text = shown(step.name, valueAt(invoice, line, step.name), currency);
      return edit(invoice, draft, { ...step, type: "line", text });
    }
    case "confirm cell": {
      const from = linesOf(invoice, draft)[step.index]?.from ?? null;
      return from === null ? draft : confirming(draft, [originOf(from, step.name)]);
    }
    case "confirm lines":
      return confirming(
        draft,
        invoice.line_items.flatMap((line, index) =>
          LINE_FIELDS.filter((name) => isUnclear(line, name)).map((name) => originOf(index, name)),
        ),
      );
    case "add line": {
      const lines = linesOf(invoice, draft);
      return { ...draft, lines: [...lines, { key: newKey(lines), from: null, typed: {} }] };
    }
    case "remove line":
      return withLines(
        invoice,
        draft,
        linesOf(invoice, draft).filter((_, index) => index !== step.index),
      );
    case "restore lines": {
      const lines = [...linesOf(invoice, draft)];
      for (const from of removedLines(invoice, draft)) {
        lines.splice(placeFor(from, lines), 0, asItWas(from));
      }
      return withLines(invoice, draft, lines);
    }
    case "undo lines":
      return {
        ...draft,
        lines: null,
        confirmed: draft.confirmed.filter((name) => name in invoice.fields),
        disputed: draft.disputed.filter((name) => name in invoice.fields),
      };
    case "insist":
      return { ...draft, disputed: settled(draft, step.on) };
    case "discard":
      return EMPTY;
  }
}

function settled(draft: Draft, name: Disputed): Draft["disputed"] {
  return draft.disputed.filter((other) => other !== name);
}

/** Nothing counts as typed that the box said already. */
export function put<Name extends Box>(
  typed: Typed<Name>,
  name: Name,
  text: string,
  first: string,
): Typed<Name> {
  const { [name]: _, ...others } = typed;
  return (text === first ? others : { ...others, [name]: text }) as Typed<Name>;
}

/** What was typed the way the box writes it. Null if there is nothing to tidy, or no telling how. */
function tidied(
  name: Box,
  typed: string | undefined,
  first: string | null,
  currency: string | null,
): string | null {
  if (typed === undefined) return null;
  const now = read(name, typed, { currency });
  if ("problem" in now) return null;
  return shown(name, isSame(name, now.value, first) ? first : now.value, currency);
}

/** Amounts that were typed before the currency was chosen go on meaning the same. */
export function inCurrency(currency: string | null, before: string | null, draft: Draft): Draft {
  // Nothing is rewritten under the cursor of somebody who is still typing.
  if (currency === before) return draft;
  const again = <Name extends Box>(typed: Typed<Name>): Typed<Name> =>
    Object.fromEntries(
      Object.entries<string | undefined>(typed).map(([name, text]) => [
        name,
        rewritten(name as Name, text ?? "", before, currency),
      ]),
    ) as Typed<Name>;
  return {
    ...draft,
    fields: again(draft.fields),
    lines: draft.lines?.map((line) => ({ ...line, typed: again(line.typed) })) ?? null,
  };
}

function rewritten(name: Box, text: string, before: string | null, currency: string | null) {
  const meant = read(name, text, { currency: before });
  return "value" in meant ? shown(name, meant.value, currency) : text;
}

function confirming(draft: Draft, names: Draft["confirmed"]): Draft {
  return { ...draft, confirmed: [...new Set([...draft.confirmed, ...names])] };
}

function newKey(lines: readonly DraftLine[]): string {
  const used = lines.map(({ key }) => (key.startsWith("new ") ? Number(key.slice(4)) : 0));
  return `new ${Math.max(0, ...used) + 1}`;
}

export function withLines(invoice: InvoiceDetail, draft: Draft, lines: DraftLine[]): Draft {
  const same =
    lines.length === invoice.line_items.length &&
    lines.every((line, index) => line.from === index && !Object.keys(line.typed).length);
  return { ...draft, lines: same ? null : lines };
}

export function isChanged(draft: Draft): boolean {
  return (
    draft.kind !== null ||
    draft.lines !== null ||
    draft.confirmed.length > 0 ||
    Object.keys(draft.fields).length > 0
  );
}

export type ToSend = {
  changes: Corrections;
  /** What can't be sent as it is, by box. */
  problems: Record<string, Trouble>;
  /** The lines in the order in which the invoice has them after this, by their keys. */
  rows: readonly string[];
};

export function toCorrections(invoice: InvoiceDetail, draft: Draft): ToSend {
  const currency = currencyOf(invoice, draft);
  const changes: Corrections = {};
  const problems: Record<string, Trouble> = {};
  const confirmed = new Set<string>(draft.confirmed);
  const disputed = new Set<string>(draft.disputed);

  if (draft.kind && disputed.has("document_type")) {
    const { document_type: value } = invoice;
    const step: Edit = { type: "kind", value };
    problems.document_type = dispute(otherValue(TYPES[value]), "document_type", step);
  } else if (draft.kind) {
    changes.document_type = draft.kind;
  }
  const cells = draft.confirmed.filter((name) => !(name in invoice.fields));
  for (const name of draft.confirmed) {
    if (name in invoice.fields) {
      Object.assign(changes, { [name]: invoice.fields[name as FieldName].value });
    }
  }
  for (const [name, text] of Object.entries(draft.fields) as [FieldName, string][]) {
    const now = read(name, text, { currency });
    if ("problem" in now) {
      problems[name] = trouble(now, name, currency, (text) => ({ type: "field", name, text }));
    } else if (disputed.has(name)) {
      const theirs = shown(name, invoice.fields[name].value, currency);
      problems[name] = dispute(otherValue(theirs), name, { type: "undo", name });
    } else {
      Object.assign(changes, { [name]: now.value });
    }
  }
  const lines = linesOf(invoice, draft);
  if (!draft.lines && !cells.length) {
    return { changes, problems, rows: lines.map(({ key }) => key) };
  }
  if (draft.lines && disputed.has("line_items")) {
    const theirs = invoice.line_items.length;
    const now = theirs === 1 ? "There is 1 now." : `There are ${number(theirs)} now.`;
    const problem = `Somebody else changed the line items. ${now}`;
    problems.line_items = dispute(problem, "line_items", { type: "undo lines" });
  }

  let readable = !problems.line_items;
  const items: NewLine[] = [];
  const rows: string[] = [];
  for (const [index, line] of lines.entries()) {
    if (isBlank(invoice, line)) continue;
    const item: NewLine = line.from === null ? {} : { was: line.from };
    for (const name of LINE_FIELDS) {
      const text = line.typed[name];
      if (text === undefined) {
        // What nobody touched is left out, so that it keeps its doubts.
        if (confirmed.has(originOf(line.from, name))) item[name] = valueAt(invoice, line, name);
        continue;
      }
      const now = read(name, text, { currency });
      const origin = originOf(line.from, name);
      const box = `line_items.${index}.${name}`;
      if ("problem" in now) {
        problems[box] = trouble(now, name, currency, (text) => ({
          type: "line",
          index,
          name,
          text,
        }));
      } else if (disputed.has(origin)) {
        const theirs = shown(name, valueAt(invoice, line, name), currency);
        problems[box] = dispute(otherValue(theirs), origin, { type: "undo cell", index, name });
      } else {
        item[name] = now.value;
        continue;
      }
      readable = false;
    }
    items.push(item);
    rows.push(line.key);
  }
  if (readable) changes.line_items = items;
  return { changes, problems, rows };
}

function dispute(problem: string, on: Disputed, giveIn: Edit): Trouble {
  return {
    problem,
    choices: [
      { text: "Use theirs", step: giveIn },
      { text: "Keep mine", step: { type: "insist", on } },
    ],
  };
}

function otherValue(theirs: string): string {
  return theirs ? `Somebody else changed this to ${theirs}.` : "Somebody else removed this value.";
}

function trouble(
  { problem, either }: Extract<Reading, { problem: string }>,
  name: Box,
  currency: string | null,
  typing: (text: string) => Edit,
): Trouble {
  const texts = either?.map((value) => shown(name, value, currency));
  return texts
    ? { problem, choices: texts.map((text) => ({ text, step: typing(text) })) }
    : { problem };
}

/** A line with nothing in it is none. */
function isBlank(invoice: InvoiceDetail, line: DraftLine): boolean {
  return LINE_FIELDS.every((name) => {
    const text = line.typed[name];
    return text === undefined ? valueAt(invoice, line, name) === null : !text.trim();
  });
}
