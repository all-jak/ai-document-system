"use client";

import { Check, Columns3, Plus, Undo2, X } from "lucide-react";
import { type KeyboardEvent, memo, useState } from "react";
import { Button } from "@/components/button";
import { th } from "@/components/list";
import { Stroke } from "@/components/stroke";
import type { Look } from "@/features/pages/mark";
import type { InvoiceDetail } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { count } from "@/lib/format";
import { useGuard } from "@/lib/use-guard";
import { useSteady } from "@/lib/use-steady";
import { boxId, COLUMNS, goTo, labelOf, returnTo } from "./boxes";
import { cellOf, type DraftLine, isUnclear, linesOf, placeFor, removedLines } from "./draft";
import { Choices, type FormProps, INKS } from "./field-box";
import { LINE_FIELDS, type LineField } from "./fields";
import { isLineName, isUnsettled, lineOf, lookOf, unclearLines } from "./look";
import { noteId } from "./say";

/** Few invoices have these for each line. They are shown for those that do. */
const SELDOM: readonly LineField[] = ["discount_rate", "discount", "tax"];

type Layout = {
  block: string;
  row: string;
  places: Partial<Record<LineField, string>>;
  remove: string;
  /** The head of the numbers belongs to that of the description above it. */
  above: string;
  below: string;
  /** The first number of a line begins where its description begins. */
  first: string;
  start: string;
};

/** Where there is little room, the numbers of a line stand below its description. */
const USUAL: Layout = {
  block: "@max-lg:block",
  row: "@max-lg:grid @max-lg:grid-cols-[4.25rem_minmax(0,1fr)_3.25rem_minmax(0,1.15fr)_2rem]",
  places: {
    description: "@max-lg:col-span-4 @max-lg:col-start-1",
    quantity: "@max-lg:row-start-2 @lg:w-[13%]",
    unit_price: "@max-lg:row-start-2 @lg:w-[17%]",
    tax_rate: "@max-lg:row-start-2 @lg:w-[10%]",
    amount: "@max-lg:row-start-2 @lg:w-[19%]",
  },
  remove: "@max-lg:col-start-5 @max-lg:row-start-1",
  above: "@max-lg:pb-0",
  below: "@max-lg:pt-1",
  first: "@max-lg:pl-3! @max-lg:text-left! @lg:text-right!",
  start: "@max-lg:justify-start",
};

/** So many numbers always stand below the description, on a phone in two rows. */
const FULL: Layout = {
  block: "block",
  row: "grid grid-cols-[repeat(4,minmax(0,1fr))_2rem] @lg:grid-cols-[4.25rem_minmax(0,1fr)_5rem_minmax(0,1fr)_3.25rem_minmax(0,1fr)_minmax(0,1.1fr)_2rem]",
  places: {
    description: "col-start-1 col-end-5 row-start-1 @lg:col-end-8",
    quantity: "col-start-1 row-start-2",
    unit_price: "col-start-2 row-start-2",
    discount_rate: "col-start-3 row-start-2",
    discount: "col-start-4 row-start-2",
    tax_rate: "col-start-1 row-start-3 @lg:col-start-5 @lg:row-start-2",
    tax: "col-start-2 row-start-3 @lg:col-start-6 @lg:row-start-2",
    amount: "col-start-3 col-end-5 row-start-3 @lg:col-start-7 @lg:col-end-8 @lg:row-start-2",
  },
  remove: "col-start-5 row-start-1 @lg:col-start-8",
  above: "pb-0",
  below: "py-1",
  first: "pl-3! text-left!",
  start: "justify-start",
};

/** More lines than this appear only when asked for: every one of them is five inputs or more. */
const FIRST = 60;

/** What the colour of a value says to those who see it. */
const SAID = {
  unclear: "Hard to read",
  withheld: "Left empty",
  look: "Check this",
  wrong: "Doesn’t add up",
};
const saidId = (what: keyof typeof SAID) => `said-${what}`;

export function Lines(form: FormProps) {
  const { invoice, draft, troubles, editable, onEdit, onActive, onSettle } = form;
  const on = useSteady({ onEdit, onActive, onSettle, onRemove: remove });
  const [all, setAll] = useState(false);
  const [full, setFull] = useState(false);
  const lines = linesOf(invoice, draft);
  const removed = removedLines(invoice, draft);
  const guard = useGuard(`${lines.length}`);
  // Once they are there, they stay, even if the only value in them is removed again.
  if (!full && SELDOM.some((name) => isUsed(invoice, lines, name))) setFull(true);
  const layout = full ? FULL : USUAL;
  const columns = LINE_FIELDS.filter((name) => full || !SELDOM.includes(name));
  const unclear = unclearLines(invoice, draft);
  const shown = all ? lines : lines.slice(0, Math.max(FIRST, reaching(invoice)));
  const unsolved = Object.entries(troubles).filter(([name]) => isLineName(name));
  const below = editable || !lines.length || shown.length < lines.length;

  function add() {
    setAll(true);
    onEdit({ type: "add line" });
    requestAnimationFrame(() => goTo(`line_items.${lines.length}.description`));
  }

  function remove(index: number) {
    // The next line has just moved to where this press lands.
    if (!guard.isMeant()) return;
    onEdit({ type: "remove line", index });
    const next = Math.min(index, lines.length - 2);
    requestAnimationFrame(() => goTo(next < 0 ? "line_items" : `line_items.${next}.remove`));
  }

  function restore() {
    const at = placeFor(removed[0] ?? 0, lines);
    onEdit({ type: "restore lines" });
    requestAnimationFrame(() => returnTo(`line_items.${at}.description`));
  }

  function showAll() {
    setAll(true);
    requestAnimationFrame(() => returnTo(`line_items.${shown.length}.description`));
  }

  function showFull() {
    setFull(true);
    requestAnimationFrame(() => returnTo("line_items.0.discount_rate"));
  }

  return (
    <section
      aria-label="Line items"
      className={cx(
        "border border-rule-strong",
        lines.length || draft.lines ? "bg-paper" : "bg-marker-wash",
      )}
    >
      {lines.length > 0 && (
        <table className={cx("w-full table-fixed", layout.block)}>
          <thead className={cx("border-rule-strong border-b", layout.block)}>
            <tr className={layout.row}>
              {columns.map((name) => (
                <th
                  key={name}
                  scope="col"
                  className={cx(
                    th,
                    "px-2! first:pl-3!",
                    layout.places[name],
                    name === "description" ? layout.above : layout.below,
                    name === "quantity" ? layout.first : name !== "description" && "text-right!",
                    name === "amount" && !editable && "pr-3!",
                  )}
                >
                  {COLUMNS[name]}
                </th>
              ))}
              {editable && (
                <th scope="col" className={cx("w-8", layout.remove)}>
                  <span className="sr-only">Remove</span>
                </th>
              )}
            </tr>
          </thead>
          <tbody className={cx(layout.block, !below && "[&>tr:last-child]:border-b-0")}>
            {shown.map((line, index) => (
              <Line key={line.key} {...form} {...{ line, index, columns, layout, on }} />
            ))}
          </tbody>
        </table>
      )}
      {unsolved.map(([name, trouble]) => (
        <div key={name} className="px-3 pt-2">
          <p id={noteId(boxId(name))} className="text-sm text-wrong">
            {lineOf(name) && `${labelOf(name)}: `}
            {trouble.problem}
          </p>
          <Choices name={name} trouble={trouble} onEdit={onEdit} />
        </div>
      ))}
      {below && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-3 py-2">
          {!lines.length && <p className="flex-1 text-ink-strong">No line items were found.</p>}
          {shown.length < lines.length && (
            <Button size="small" onClick={showAll}>
              Show all {count(lines.length, "line")}
            </Button>
          )}
          {editable && (
            <Button id={boxId("line_items")} size="small" look="quiet" icon={Plus} onClick={add}>
              Add a line
            </Button>
          )}
          {editable && removed.length > 0 && (
            <Button size="small" look="quiet" icon={Undo2} onClick={restore}>
              {removed.length === 1
                ? "Bring back the removed line"
                : `Bring back ${count(removed.length, "removed line")}`}
            </Button>
          )}
          {editable && lines.length > 0 && !full && (
            <Button size="small" look="quiet" icon={Columns3} onClick={showFull}>
              Show discount and tax
            </Button>
          )}
          {editable && unclear.length > 0 && (
            <Button
              size="small"
              icon={Check}
              className="ml-auto"
              onClick={() => onSettle("line_items")}
            >
              {unclear.length === 1
                ? `Line ${(unclear[0] ?? 0) + 1} is right`
                : `These ${count(unclear.length, "line")} are right`}
            </Button>
          )}
        </div>
      )}
      {(Object.keys(SAID) as (keyof typeof SAID)[]).map((what) => (
        <p key={what} id={saidId(what)} hidden>
          {SAID[what]}
        </p>
      ))}
    </section>
  );
}

function isUsed(invoice: InvoiceDetail, lines: readonly DraftLine[], name: LineField): boolean {
  return (
    invoice.line_items.some((line) => line[name] !== null || isUnclear(line, name)) ||
    lines.some((line) => line.typed[name] !== undefined)
  );
}

/** How many lines it takes until everything that needs a look is among them. */
function reaching(invoice: InvoiceDetail): number {
  const reported = invoice.issues.map((issue) => lineOf(issue.field ?? "")?.index ?? -1);
  const unclear = invoice.line_items.findLastIndex((line) =>
    LINE_FIELDS.some((name) => isUnclear(line, name)),
  );
  return Math.max(unclear, ...reported) + 1;
}

type Handlers = Pick<FormProps, "onEdit" | "onActive" | "onSettle"> & {
  onRemove: (index: number) => void;
};

type LineProps = Omit<FormProps, keyof Handlers> & {
  line: DraftLine;
  index: number;
  columns: readonly LineField[];
  layout: Layout;
  on: Handlers;
};

function Line({
  invoice,
  draft,
  troubles,
  editable,
  active,
  line,
  index,
  columns,
  layout,
  on,
}: LineProps) {
  function said(name: string, column: LineField, look: Look): string | undefined {
    if (troubles[name]) return noteId(boxId(name));
    if (look === "wrong") return saidId("wrong");
    if (look !== "look") return undefined;
    if (!isUnsettled(invoice, draft, index, column)) return saidId("look");
    const was = line.from === null ? undefined : invoice.line_items[line.from];
    return saidId(was?.status[column] === "rejected" ? "withheld" : "unclear");
  }

  return (
    <tr
      className={cx(
        layout.row,
        "border-rule border-b",
        active?.startsWith(`line_items.${index}.`) && "bg-wash",
      )}
    >
      {columns.map((column) => {
        const name = `line_items.${index}.${column}`;
        const look = lookOf(invoice, draft, name);
        return (
          <Cell
            key={column}
            {...{ name, index, column, look, editable, layout, on }}
            text={cellOf(invoice, draft, line, column)}
            isTyped={line.typed[column] !== undefined}
            isRefused={troubles[name] !== undefined}
            said={said(name, column, look)}
          />
        );
      })}
      {editable && (
        <td className={cx("p-0 text-center", layout.remove)}>
          <button
            id={boxId(`line_items.${index}.remove`)}
            type="button"
            aria-label={`Remove line ${index + 1}`}
            onClick={() => on.onRemove(index)}
            className="grid size-8 place-items-center rounded-box text-rule-strong transition-colors duration-150 hover:bg-wrong-wash hover:text-wrong"
          >
            <X aria-hidden size={14} />
          </button>
        </td>
      )}
    </tr>
  );
}

/**
 * One value of a line. It is given only what it shows, so that of hundreds of them only the one is
 * drawn again in which somebody types.
 */
const Cell = memo(function Cell({
  name,
  index,
  column,
  text,
  look,
  isTyped,
  isRefused,
  said,
  editable,
  layout,
  on: { onEdit, onActive, onSettle },
}: {
  name: string;
  index: number;
  column: LineField;
  text: string;
  look: Look;
  isTyped: boolean;
  isRefused: boolean;
  /** The id of what is heard with it. */
  said: string | undefined;
  editable: boolean;
  layout: Layout;
  on: Handlers;
}) {
  function press(event: KeyboardEvent<HTMLInputElement>) {
    if (!editable || event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.key === "Enter") {
      event.preventDefault();
      if (!event.repeat) onSettle(name);
    } else if (event.key === "Escape") {
      if (isTyped) {
        onEdit({ type: "undo cell", index, name: column });
      } else {
        event.currentTarget.blur();
        onActive(null);
      }
    }
  }

  const place = cx(
    column === "description" ? "pl-3" : "text-right figures",
    column === "quantity" && layout.first,
    column === "amount" && !editable && "pr-3",
  );

  return (
    <td
      className={cx(
        "relative p-0 pointer-coarse:text-md",
        layout.places[column],
        look === "look" && "bg-marker-wash",
        (look === "wrong" || isRefused) && "bg-wrong-wash",
      )}
    >
      {look === "look" && (
        <Stroke
          text={text}
          className={cx(
            "px-2",
            INKS.look,
            place,
            column !== "description" && "justify-end",
            column === "quantity" && layout.start,
          )}
        />
      )}
      <input
        id={boxId(name)}
        type="text"
        inputMode={column === "description" ? undefined : "decimal"}
        value={text}
        readOnly={!editable}
        aria-label={labelOf(name)}
        aria-invalid={isRefused || undefined}
        aria-describedby={said}
        title={column === "description" ? text : undefined}
        autoComplete="off"
        spellCheck={false}
        onFocus={() => onActive(name)}
        onBlur={() => onEdit({ type: "leave line", index, name: column })}
        onChange={(event) =>
          onEdit({ type: "line", index, name: column, text: event.target.value })
        }
        onKeyDown={press}
        className={cx(
          "relative h-8 w-full min-w-0 truncate bg-transparent px-2 text-print -outline-offset-2",
          place,
          look !== "read" && INKS[look],
        )}
      />
    </td>
  );
});
