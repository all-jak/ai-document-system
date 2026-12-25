"use client";

import { useQuery } from "@tanstack/react-query";
import { Check } from "lucide-react";
import type { KeyboardEvent } from "react";
import { Button } from "@/components/button";
import { Hint } from "@/components/hint";
import { CurrencyOptions, SlipBox, slipInput, slipSelect, type Tone } from "@/components/slip";
import { Stroke } from "@/components/stroke";
import type { Look } from "@/features/pages/mark";
import { optionsQuery } from "@/lib/api/queries";
import type { DocumentType, FieldName, InvoiceDetail } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { TYPES } from "@/lib/kind";
import { boxId, labelOf, returnTo } from "./boxes";
import { type Draft, type Edit, type Trouble, textOf } from "./draft";
import { isTotal } from "./fields";
import { LABELS, lookOf, noteOn } from "./look";
import { heardWith, noteId, Say, stateOf, stateOfType } from "./say";

export type FormProps = {
  invoice: InvoiceDetail;
  draft: Draft;
  /** What can't be read or was refused, by box. */
  troubles: Readonly<Record<string, Trouble>>;
  editable: boolean;
  active: string | null;
  onEdit: (step: Edit) => void;
  onActive: (name: string | null) => void;
  /** This value is right, or all the lines are: on to the next. */
  onSettle: (name: string) => void;
};

const TONES: Record<Look, Tone> = {
  read: "plain",
  empty: "plain",
  person: "person",
  look: "look",
  wrong: "wrong",
};

export const INKS: Record<Look, string> = {
  read: "font-medium",
  empty: "",
  look: "font-medium",
  person: "font-medium text-pen!",
  wrong: "font-medium text-wrong!",
};

/** One value of an invoice: what was read, how sure that is, and room to correct it. */
export function FieldBox({
  name,
  row = false,
  className,
  ...form
}: FormProps & {
  name: FieldName;
  /** One amount below the other, in line with the amounts of the line items. */
  row?: boolean;
  className?: string;
}) {
  const { invoice, draft, troubles, editable, active, onEdit, onActive } = form;
  const look = lookOf(invoice, draft, name);
  const state = stateOf(invoice, draft, name, look);
  const trouble = troubles[name];
  const note = trouble ? null : noteOn(invoice, name);
  const id = boxId(name);
  const about = heardWith(id, { state: trouble ? null : state, note: trouble ?? note });
  const unsure = look === "look" && invoice.fields[name].value !== null;
  const text = textOf(invoice, draft, name);
  const figures = isTotal(name) && "text-right figures";

  return (
    <SlipBox
      label={LABELS[name]}
      htmlFor={id}
      tone={trouble ? "wrong" : TONES[look]}
      active={active === name}
      aside={state && <Say box={id} text={state} look={look} />}
      row={row}
      className={className}
    >
      <div
        className={cx(
          "flex items-center",
          row ? "min-w-24 flex-1 gap-2" : "gap-1",
          row && !editable && "pr-3",
        )}
      >
        {name === "currency" ? (
          <CurrencyChoice {...form} about={about} look={look} />
        ) : (
          <span className="relative min-w-0 flex-1">
            {look === "look" && (
              <Stroke
                text={text}
                className={cx("text-md", INKS.look, figures && "justify-end figures")}
              />
            )}
            <input
              id={id}
              type="text"
              inputMode={isTotal(name) ? "decimal" : undefined}
              value={text}
              readOnly={!editable}
              placeholder={look === "look" ? undefined : "None"}
              autoComplete="off"
              spellCheck={false}
              aria-invalid={trouble ? true : undefined}
              aria-describedby={about}
              onFocus={() => onActive(name)}
              onBlur={() => onEdit({ type: "leave", name })}
              onChange={(event) => onEdit({ type: "field", name, text: event.target.value })}
              onKeyDown={(event) => press(event, name, undoing(draft, name), form)}
              className={cx(slipInput, INKS[look], figures)}
            />
          </span>
        )}
        {editable && (
          <span className={cx("shrink-0", row && "grid w-8 place-items-center")}>
            {unsure && <IsRight name={name} step={{ type: "confirm", name }} onEdit={onEdit} />}
          </span>
        )}
      </div>
      {(trouble || note) && (
        <p
          id={noteId(id)}
          className={cx(
            "text-sm",
            trouble ? "text-wrong" : "text-ink-strong",
            row && "basis-full pb-1.5",
          )}
        >
          {trouble ? trouble.problem : note?.text}
          {note?.quote && <span className="ml-1.5 font-mono text-print">{note.quote}</span>}
        </p>
      )}
      {trouble && <Choices name={name} trouble={trouble} onEdit={onEdit} />}
    </SlipBox>
  );
}

/** Settles a doubt about a value without changing it. */
function IsRight({
  name,
  step,
  onEdit,
}: {
  name: string;
  step: Edit;
  onEdit: (step: Edit) => void;
}) {
  return (
    <Hint text="This is right">
      <Button
        size="small"
        icon={Check}
        label={`${labelOf(name)} is right`}
        onClick={() => {
          onEdit(step);
          // Enter goes on from there.
          returnTo(name);
        }}
      />
    </Hint>
  );
}

/** What can be meant by a value that can be read in more than one way. */
export function Choices({
  name,
  trouble,
  onEdit,
}: {
  name: string;
  trouble: Trouble;
  onEdit: (step: Edit) => void;
}) {
  if (!trouble.choices) return null;
  return (
    <span className="mt-1.5 mb-1 flex flex-wrap gap-1.5">
      {trouble.choices.map(({ text, step }) => (
        <Button
          key={text}
          size="small"
          onClick={() => {
            onEdit(step);
            returnTo(name);
          }}
        >
          {text}
        </Button>
      ))}
    </span>
  );
}

function undoing(draft: Draft, name: FieldName): Edit | null {
  return draft.fields[name] === undefined ? null : { type: "undo", name };
}

/** Escape brings back what was there. Once there is nothing to undo, it leaves the box. */
function press(
  event: KeyboardEvent<HTMLElement>,
  name: string,
  undo: Edit | null,
  { editable, onEdit, onActive, onSettle }: FormProps,
) {
  if (!editable || event.ctrlKey || event.metaKey || event.altKey) return;
  if (event.key === "Enter") {
    event.preventDefault();
    if (!event.repeat) onSettle(name);
  } else if (event.key === "Escape") {
    if (undo) {
      onEdit(undo);
    } else {
      event.currentTarget.blur();
      onActive(null);
    }
  }
}

function CurrencyChoice({
  about,
  look,
  ...form
}: FormProps & { about: string | undefined; look: Look }) {
  const { invoice, draft, editable, onEdit, onActive } = form;
  const options = useQuery(optionsQuery);
  const value = textOf(invoice, draft, "currency");
  const codes = options.data?.currencies ?? [];
  return (
    <select
      id={boxId("currency")}
      value={value}
      disabled={!editable}
      aria-describedby={about}
      onFocus={() => onActive("currency")}
      onChange={(event) => onEdit({ type: "field", name: "currency", text: event.target.value })}
      onKeyDown={(event) => press(event, "currency", undoing(draft, "currency"), form)}
      className={cx(slipInput, slipSelect, INKS[look])}
    >
      <option value="">None</option>
      {value && !codes.includes(value) && <option value={value}>{value}</option>}
      <CurrencyOptions codes={codes} />
    </select>
  );
}

/** What sort of document it is, which decides what has to be on it. */
export function KindBox({ className, ...form }: FormProps & { className?: string }) {
  const { invoice, draft, troubles, editable, active, onEdit, onActive } = form;
  const name = "document_type";
  const look = lookOf(invoice, draft, name);
  const state = stateOfType(invoice, draft, look);
  const trouble = troubles[name];
  const id = boxId(name);
  const choose = (value: DocumentType): Edit => ({ type: "kind", value });
  const undo = draft.kind ? choose(invoice.document_type) : null;
  return (
    <SlipBox
      label={labelOf(name)}
      htmlFor={id}
      tone={trouble ? "wrong" : TONES[look]}
      active={active === name}
      aside={state && <Say box={id} text={state} look={look} />}
      className={className}
    >
      <div className="flex items-center gap-1">
        <select
          id={id}
          value={draft.kind ?? invoice.document_type}
          disabled={!editable}
          aria-invalid={trouble ? true : undefined}
          aria-describedby={heardWith(id, { state: trouble ? null : state, note: trouble })}
          onFocus={() => onActive(name)}
          onChange={(event) => onEdit(choose(event.target.value as DocumentType))}
          onKeyDown={(event) => press(event, name, undo, form)}
          className={cx(slipInput, slipSelect, INKS[look])}
        >
          {Object.entries(TYPES).map(([value, text]) => (
            <option key={value} value={value}>
              {text}
            </option>
          ))}
        </select>
        {editable && look === "look" && (
          <IsRight name={name} step={{ type: "confirm kind" }} onEdit={onEdit} />
        )}
      </div>
      {trouble && (
        <>
          <p id={noteId(id)} className="text-sm text-wrong">
            {trouble.problem}
          </p>
          <Choices name={name} trouble={trouble} onEdit={onEdit} />
        </>
      )}
    </SlipBox>
  );
}
