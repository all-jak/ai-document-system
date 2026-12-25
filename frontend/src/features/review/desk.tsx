"use client";

import { useQuery } from "@tanstack/react-query";
import type { Route } from "next";
import Link from "next/link";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { FileIcon } from "@/components/file-icon";
import { Slip } from "@/components/slip";
import { INVOICE_STATUS, Status } from "@/components/status";
import { isUnfinished } from "@/features/live/progress";
import { Viewer } from "@/features/pages/viewer";
import { useRights } from "@/features/session/me";
import { invoiceQuery, nextInvoiceQuery } from "@/lib/api/queries";
import type { FieldName, InvoiceDetail } from "@/lib/api/types";
import { number, place } from "@/lib/format";
import { TYPES } from "@/lib/kind";
import { useGuard } from "@/lib/use-guard";
import { goTo, isBox, isChosen, labelOf, returnTo } from "./boxes";
import { DecisionBar, isDecided } from "./decision-bar";
import {
  currencyOf,
  type Draft,
  type DraftLine,
  type Edit,
  EMPTY,
  edit,
  isChanged,
  linesOf,
  type Trouble,
  toCorrections,
} from "./draft";
import { FieldBox, type FormProps, KindBox } from "./field-box";
import type { LineField } from "./fields";
import { History } from "./history";
import { IssueList } from "./issue-list";
import { Lines } from "./lines";
import { evidenceOf, isUnsettled, lineOf, lookOf, marksOf } from "./look";
import { nextToCheck } from "./next";
import { decimalMarkOf, read, shown } from "./reading";
import { Totals } from "./totals";
import { useDraft } from "./use-draft";
import { hasErrors, useReview } from "./use-review";

/** An invoice beside the page it was read from, to be checked, corrected and decided on. */
export function Desk({ invoice: fetched }: { invoice: InvoiceDetail }) {
  const { review: mayReview } = useRights();
  const { invoice, draft: typed, change } = useDraft(fetched);
  const review = useReview(invoice, {
    onHeld: (saved) => goTo(nextToCheck(saved, EMPTY, null) ?? ""),
  });
  // Until the next invoice is there, this one stays as it was when it was decided on.
  const isOpen = review.isLeaving || !isDecided(invoice);
  const editable = mayReview && isOpen && !isUnfinished(invoice.document.status);
  // Typed before somebody else has decided on the invoice, it is no part of what they decided on.
  const draft = editable ? typed : EMPTY;
  const [first] = useState(() => (editable ? nextToCheck(invoice, draft, null) : null));
  const [active, setActive] = useState(first);
  const [page, setPage] = useState(() => pageOf(invoice, draft, first));
  /** The box somebody is typing in. What is in there may not be finished, so nothing is said yet. */
  const [typing, setTyping] = useState<string | null>(null);
  const head = useRef<HTMLHeadingElement>(null);
  const main = useRef<HTMLButtonElement>(null);
  const arrival = useGuard(invoice.id);
  const guard = useGuard(`${invoice.version} ${review.busy !== null}`);
  const next = useQuery(nextInvoiceQuery(invoice.id));
  const nextId = next.data?.record_id ?? null;
  const nextOne = useQuery({ ...invoiceQuery(nextId ?? ""), enabled: nextId !== null });

  const changed = isChanged(draft);
  const { changes, problems, rows } = toCorrections(invoice, draft);
  const refused = refusals(review.refused, linesOf(invoice, draft));
  const troubles: Record<string, Trouble> = {
    ...refused,
    ...Object.fromEntries(Object.entries(problems).filter(([name]) => name !== typing)),
  };
  const hasPlace = Object.keys(refused).some(isBox);

  // Typing changes the buttons as well, but whoever is typing knows that and may save at once.
  useLayoutEffect(() => {
    if (!changed) guard.restart();
  }, [guard, changed]);

  useEffect(() => {
    // On a phone a box would open the keyboard over the page.
    if (first && !matchMedia("(pointer: coarse)").matches) goTo(first);
    else head.current?.focus({ preventScroll: true });
  }, [first]);

  const title = `${TYPES[invoice.document_type]} ${invoice.invoice_number ?? "without a number"}`;
  useEffect(() => {
    document.title = `${title} · AI Doc System`;
  }, [title]);

  function activate(name: string | null) {
    setActive(name);
    const found = name && evidenceOf(invoice, draft, name);
    if (found) setPage(found.page);
  }

  function onEdit(step: Edit) {
    // The invoice was decided on, and the next one is about to be shown.
    if (review.busy?.decision) return;
    if (step.type === "field") setTyping(step.name);
    else if (step.type === "line") setTyping(`line_items.${step.index}.${step.name}`);
    else setTyping(null);
    if (review.error && !step.type.startsWith("leave")) review.forget();
    change(step);
  }

  /** This is right: on to the next value that needs a look, or to the button at the end. */
  function settle(name: string) {
    // Nobody can have read it yet.
    if (arrival.isTooSoon()) return;
    setTyping(null);
    if (problems[name] && name !== "line_items") return;
    const steps = settling(invoice, draft, name);
    for (const step of steps) onEdit(step);
    const after = steps.reduce((now, step) => edit(invoice, now, step), draft);
    const following = nextToCheck(invoice, after, name);
    if (following && goTo(following)) return;
    main.current?.focus();
    guard.restart();
  }

  function save(decision?: "approved") {
    setTyping(null);
    const [unreadable] = Object.keys(problems);
    if (unreadable) goTo(unreadable);
    else if (changed && !review.busy) review.act({ save: { changes, draft, rows }, decision });
  }

  /** On from a button that is gone: to what can't be saved like this, or else to the main one. */
  function goOn() {
    const [unsolved] = Object.keys(problems);
    if (!(unsolved && returnTo(unsolved))) main.current?.focus();
  }

  function approve() {
    if (changed) save("approved");
    // Whoever approves something that doesn't add up has to mean it.
    else if (hasErrors(invoice)) main.current?.focus();
    else if (!review.busy) review.act({ decision: "approved" });
  }

  useKeys({
    approve: () => editable && guard.isMeant() && approve(),
    save: () => editable && save(),
  });

  /** A word or a cell was clicked on the page, where a "1.234" means what it means there. */
  function pick(printed: string) {
    if (!active) return;
    const line = lineOf(active);
    const name = (line ? line.column : active) as FieldName | LineField;
    const currency = currencyOf(invoice, draft);
    const meant = read(name, printed, { currency, decimal: decimalMarkOf(invoice) });
    const text = "value" in meant ? shown(name, meant.value, currency) : printed;
    onEdit(
      line
        ? { type: "line", index: line.index, name: name as LineField, text }
        : { type: "field", name: name as FieldName, text },
    );
    setTyping(null);
  }

  const form: FormProps = {
    invoice,
    draft,
    troubles,
    editable,
    active,
    onEdit,
    onActive: activate,
    onSettle: settle,
  };
  const line = active ? lineOf(active) : null;
  const ahead = nextOne.data;
  const hasLines = invoice.document_type !== "ledger_entry" || invoice.line_items.length > 0;

  return (
    <div
      data-desk
      className="flex flex-col lg:grid lg:h-dvh lg:grid-cols-[minmax(0,55fr)_minmax(0,45fr)]"
    >
      <div className="sticky top-0 z-20 h-[42dvh] border-rule-strong border-b bg-ground lg:static lg:h-dvh lg:border-r lg:border-b-0">
        <Viewer
          kind={invoice.document.kind}
          documentId={invoice.document_id}
          page={page}
          pages={invoice.document.page_count ?? 1}
          onPage={setPage}
          marks={marksOf(invoice, draft)}
          active={line ? `line_items.${line.index}` : active}
          end={line?.column === "description" ? "start" : "end"}
          onActive={goTo}
          filling={editable && active && !isChosen(active) ? labelOf(active) : null}
          onPick={pick}
          ahead={
            ahead && {
              documentId: ahead.document_id,
              kind: ahead.document.kind,
              page: pageOf(ahead, EMPTY, nextToCheck(ahead, EMPTY, null)),
            }
          }
        />
      </div>

      <div className="flex min-w-0 flex-col lg:h-dvh">
        <header className="border-rule-strong border-b px-4 py-3">
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <h1
              ref={head}
              tabIndex={-1}
              className="min-w-0 break-words font-semibold text-xl outline-none"
            >
              {title}
            </h1>
            <Status look={INVOICE_STATUS[invoice.review_status]} />
          </div>
          <div className="mt-0.5 flex flex-wrap items-center justify-between gap-x-4">
            <Link
              href={`/documents/${invoice.document_id}?page=${invoice.first_page}` as Route}
              className="flex min-w-0 items-center gap-1.5 hover:underline"
            >
              <FileIcon kind={invoice.document.kind} size={15} />
              <span className="truncate">{invoice.document.filename}</span>{" "}
              <span className="shrink-0">{placeOf(invoice)}</span>
            </Link>
            {next.data && next.data.waiting > 0 && (
              <span className="figures">{number(next.data.waiting)} waiting</span>
            )}
          </div>
        </header>

        <div className="@container flex min-h-0 flex-1 flex-col gap-4 px-4 py-4 lg:overflow-y-auto">
          <IssueList invoice={invoice} draft={draft} onChoose={goTo} />
          <Slip className="@md:grid-cols-6">
            <FieldBox name="supplier_name" className="@md:col-span-3" {...form} />
            <FieldBox name="customer_name" className="@md:col-span-3" {...form} />
            <FieldBox name="invoice_number" className="@md:col-span-3" {...form} />
            <FieldBox name="invoice_date" className="@md:col-span-3" {...form} />
            <KindBox className="@md:col-span-3" {...form} />
            <FieldBox name="currency" className="@md:col-span-3" {...form} />
          </Slip>
          {hasLines && <Lines {...form} />}
          <Totals {...form} />
          <History invoice={invoice} />
        </div>

        <DecisionBar
          invoice={invoice}
          changed={changed}
          unsaved={isChanged(typed)}
          mayReview={mayReview}
          editable={editable}
          busy={review.busy}
          error={hasPlace ? null : review.error}
          outdated={review.outdated}
          main={main}
          guard={guard}
          nextId={nextId}
          onSave={save}
          onDecide={(decision) => review.act({ decision })}
          onDiscard={() => onEdit({ type: "discard" })}
          onGoOn={goOn}
        />
      </div>
    </div>
  );
}

/** The page to start with: where the first thing to check is, or else where the invoice begins. */
function pageOf(invoice: InvoiceDetail, draft: Draft, name: string | null): number {
  return (name && evidenceOf(invoice, draft, name)?.page) || invoice.first_page;
}

function placeOf(invoice: InvoiceDetail): string | null {
  const { first_page: page, last_page: last, sheet, row } = invoice;
  const onlyPage = invoice.document.page_count === 1 && !sheet && !row;
  return onlyPage ? null : place({ page, last, sheet, row });
}

/**
 * What was typed is tidied. If that leaves the value that was read, and with it the doubt about it,
 * then somebody has just settled that it is right.
 */
function settling(invoice: InvoiceDetail, draft: Draft, name: string): Edit[] {
  if (name === "line_items") return [{ type: "confirm lines" }];
  if (name === "document_type") {
    return lookOf(invoice, draft, name) === "look" ? [{ type: "confirm kind" }] : [];
  }
  const line = lineOf(name);
  if (line) {
    const { index } = line;
    const cell = { index, name: line.column as LineField };
    const leave: Edit = { type: "leave line", ...cell };
    const isDoubtful = isUnsettled(invoice, edit(invoice, draft, leave), index, cell.name);
    return isDoubtful ? [leave, { type: "confirm cell", ...cell }] : [leave];
  }
  const field = name as FieldName;
  const leave: Edit = { type: "leave", name: field };
  const isDoubtful = lookOf(invoice, edit(invoice, draft, leave), field) === "look";
  return isDoubtful ? [leave, { type: "confirm", name: field }] : [leave];
}

/** What the server has refused, by box. It counts only the lines that it was sent. */
function refusals(
  { fields, rows }: { fields: Record<string, string>; rows: readonly string[] },
  lines: readonly DraftLine[],
): Record<string, Trouble> {
  const boxOf = (name: string) => {
    const line = lineOf(name);
    if (!line) return name;
    const index = lines.findIndex(({ key }) => key === rows[line.index]);
    return index < 0 ? "line_items" : `line_items.${index}${line.column ? `.${line.column}` : ""}`;
  };
  return Object.fromEntries(
    Object.entries(fields).map(([name, problem]) => [boxOf(name), { problem }]),
  );
}

type Keys = { approve: () => void; save: () => void };

function useKeys(keys: Keys) {
  const latest = useRef(keys);
  useEffect(() => {
    latest.current = keys;
  });
  useEffect(() => {
    function press(event: KeyboardEvent) {
      if (!event.ctrlKey && !event.metaKey) return;
      const key = event.key === "Enter" ? "approve" : event.key.toLowerCase() === "s" && "save";
      if (!key) return;
      event.preventDefault();
      if (!event.repeat) latest.current[key]();
    }
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  }, []);
}
