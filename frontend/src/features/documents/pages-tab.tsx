"use client";

import { useQuery } from "@tanstack/react-query";
import type { Route } from "next";
import Link from "next/link";
import { type PointerEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { Blank, Loading } from "@/components/blank";
import { Button } from "@/components/button";
import { Empty, Sheet } from "@/components/list";
import { Money } from "@/components/money";
import { ProblemNote } from "@/components/problem-note";
import { INVOICE_STATUS, Status } from "@/components/status";
import { isUnfinished } from "@/features/live/progress";
import { aboutPage, type PageState, type Run, runsOf } from "@/features/pages/about-pages";
import { sheetsOf, type Sheet as WorkbookSheet } from "@/features/pages/sheet";
import { Viewer } from "@/features/pages/viewer";
import { useRights } from "@/features/session/me";
import { fewInvoicesQuery, pagesQuery } from "@/lib/api/queries";
import type { DocumentDetail, FileKind, Invoice } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { count, number } from "@/lib/format";
import { isWorkbook } from "@/lib/kind";
import { useDebounced } from "@/lib/use-debounced";
import { useQueryState } from "@/lib/use-query-state";
import { useWidth } from "@/lib/use-size";
import { columnsIn, drawMarks, heightOf, MARK, pageAt, placeOf } from "./page-map";
import { READING_MS } from "./reading";
import { useDocumentWork } from "./use-document-work";

/** Where somebody was sent by a button. It is a new object every time, also for the same page. */
export type SentTo = { page: number };

/** The pages of a file as they are, with a map that shows which ones went wrong. */
export function PagesTab({
  document,
  sentTo,
}: {
  document: DocumentDetail;
  sentTo: SentTo | null;
}) {
  const [params, setParams] = useQueryState();
  const [wanted, setWanted] = useState(
    () => sentTo?.page ?? Math.max(1, Math.trunc(Number(params.get("page")))),
  );
  const [arrived, setArrived] = useState(sentTo);
  if (sentTo !== arrived) {
    setArrived(sentTo);
    if (sentTo) setWanted(sentTo.page);
  }
  const settled = useDebounced(wanted, 300);
  const unfinished = isUnfinished(document.status);
  const pages = useQuery({
    ...pagesQuery(document.id),
    refetchInterval: unfinished ? READING_MS : false,
  });

  useEffect(() => {
    setParams({ view: "pages", page: settled > 1 ? `${settled}` : null }, "replace");
  }, [settled, setParams]);

  const total = document.page_count;
  if (!total) {
    return (
      <Sheet>
        <Empty title={unfinished ? "The file is being opened" : "This file couldn’t be opened"}>
          {unfinished && <p>Its content can be seen here in a moment.</p>}
        </Empty>
      </Sheet>
    );
  }

  const page = Math.min(wanted, total);
  const known = pages.data ?? [];
  const shown = known.find((one) => one.number === page);
  const sheets = isWorkbook(document.kind) ? sheetsOf(known) : null;
  const sheet = sheets?.find(({ blocks }) => blocks.some((block) => block.page === page));
  return (
    <div className="flex flex-col-reverse gap-5 lg:grid lg:h-[max(34rem,calc(100dvh-13.5rem))] lg:grid-cols-[15rem_minmax(0,1fr)]">
      <div className="flex min-h-0 flex-col gap-6 lg:overflow-y-auto lg:pr-1">
        {pages.isError && !pages.data ? (
          <ProblemNote error={pages.error} onRetry={() => void pages.refetch()} />
        ) : sheets ? (
          sheets.length > 1 && <Sheets sheets={sheets} shown={sheet} onPage={setWanted} />
        ) : (
          total > 1 && (
            <PageMap runs={runsOf(known, total)} total={total} page={page} onPage={setWanted} />
          )
        )}
        {sheet ? (
          <OnPage
            document={document}
            first={sheet.blocks[0]?.page ?? page}
            last={sheet.blocks.at(-1)?.page ?? page}
          />
        ) : (
          !sheets && <OnPage document={document} first={page} last={page} />
        )}
      </div>
      <div className="h-[75dvh] min-h-0 border border-rule-strong bg-ground lg:h-auto">
        <Viewer
          kind={document.kind}
          documentId={document.id}
          page={page}
          pages={total}
          onPage={setWanted}
          title={shown && aboutPage(shown)}
        />
      </div>
    </div>
  );
}

// --- Which pages there are --------------------------------------------------------

const STATES: Record<PageState, { text: string; mark: string }> = {
  read: { text: "Read", mark: "fill-rail stroke-rule-strong" },
  look: { text: "Worth a look", mark: "fill-marker stroke-marker-rule" },
  failed: { text: "Couldn’t be read", mark: "fill-wrong stroke-wrong" },
  waiting: { text: "Not read yet", mark: "fill-paper stroke-rule-strong" },
};

/**
 * One mark for each page. It is a shortcut for the mouse: the same pages are reached with the
 * number above the page, and the ones that went wrong are listed below as well.
 */
function PageMap({
  runs,
  total,
  page,
  onPage,
}: {
  runs: Run[];
  total: number;
  page: number;
  onPage: (page: number) => void;
}) {
  const frame = useRef<HTMLDivElement>(null);
  const width = useWidth(frame);
  const [over, setOver] = useState<number | null>(null);
  const columns = columnsIn(width - 2);
  const shapes = drawMarks(runs, columns);
  const place = placeOf(page, columns);
  const states = (Object.keys(STATES) as PageState[]).filter((state) => shapes[state]);

  function pageUnder(event: PointerEvent<SVGSVGElement>): number | null {
    const box = event.currentTarget.getBoundingClientRect();
    return pageAt(event.clientX - box.left - 1, event.clientY - box.top - 1, columns, total);
  }

  return (
    <section aria-label="All pages" className="flex flex-col gap-3">
      <p className="font-medium text-print figures">
        {over !== null ? `Page ${number(over)}` : count(total, "page")}
      </p>
      <div ref={frame} className="max-h-[45dvh] overflow-y-auto lg:max-h-none lg:overflow-visible">
        <svg
          aria-hidden
          width="100%"
          height={heightOf(total, columns) + 2}
          className={cx("block", over !== null && "cursor-pointer")}
          onPointerMove={(event) => setOver(pageUnder(event))}
          onPointerLeave={() => setOver(null)}
          onPointerUp={(event) => {
            const under = pageUnder(event);
            if (under) onPage(under);
          }}
        >
          <g transform="translate(1 1)">
            {states.map((state) => (
              <path key={state} d={shapes[state]} className={STATES[state].mark} />
            ))}
            {over && <rect {...placeOf(over, columns)} {...MARK} className="fill-ink-strong/20" />}
            <rect
              x={place.x}
              y={place.y}
              {...MARK}
              strokeWidth={3}
              className="fill-none stroke-ink-strong"
            />
          </g>
        </svg>
      </div>
      {(states.length > 1 || states[0] !== "read") && (
        <ul className="flex flex-col gap-2">
          {states.map((state) => (
            <Legend key={state} state={state} runs={runs} onPage={onPage} />
          ))}
        </ul>
      )}
    </section>
  );
}

const MOST_LISTED = 12;

function Legend({
  state,
  runs,
  onPage,
}: {
  state: PageState;
  runs: Run[];
  onPage: (page: number) => void;
}) {
  const own = runs.filter((run) => run.state === state);
  const many = own.reduce((sum, { first, last }) => sum + last - first + 1, 0);
  const { text, mark } = STATES[state];
  const title = (
    <span className="flex items-center gap-2">
      <svg aria-hidden width={MARK.width + 2} height={MARK.height + 2} className="shrink-0">
        <rect x={1} y={1} {...MARK} className={mark} />
      </svg>
      <span className="flex-1">{text}</span>
      <span className="figures">{number(many)}</span>
    </span>
  );
  if (state === "read" || state === "waiting") return <li>{title}</li>;

  const listed = own
    .flatMap(({ first, last }) => Array.from({ length: last - first + 1 }, (_, by) => first + by))
    .slice(0, MOST_LISTED);
  return (
    <li>
      {title}
      <fieldset className="mt-1.5 flex flex-wrap gap-1 pl-5">
        <legend className="sr-only">{text}</legend>
        {listed.map((one) => (
          <Button key={one} size="small" aria-label={`Page ${one}`} onClick={() => onPage(one)}>
            {number(one)}
          </Button>
        ))}
        {many > listed.length && (
          <span className="self-center text-sm">and {number(many - listed.length)} more</span>
        )}
      </fieldset>
    </li>
  );
}

function Sheets({
  sheets,
  shown,
  onPage,
}: {
  sheets: readonly WorkbookSheet[];
  shown: WorkbookSheet | undefined;
  onPage: (page: number) => void;
}) {
  return (
    <section aria-label="All sheets" className="flex flex-col gap-2">
      <p className="font-medium text-print">{count(sheets.length, "sheet")}</p>
      <ul className="max-h-[45dvh] overflow-y-auto border border-rule-strong bg-paper lg:max-h-none lg:overflow-visible">
        {sheets.map((sheet) => {
          const page = sheet.blocks[0]?.page ?? 1;
          return (
            <li key={page} className="border-rule border-b last:border-b-0">
              <button
                type="button"
                aria-current={sheet === shown || undefined}
                onClick={() => onPage(page)}
                className={cx(
                  "flex w-full items-baseline gap-3 px-3 py-2 text-left -outline-offset-2",
                  sheet === shown ? "bg-rail font-medium text-print" : "hover:bg-wash",
                )}
              >
                <span className="min-w-0 flex-1 truncate">{sheet.name}</span>
                <span className="font-normal text-ink-strong text-sm figures">
                  {count(sheet.rows, "row")}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

// --- What is on the one that is shown -----------------------------------------------

const MOST_INVOICES = 3;

const HERE: Record<FileKind, { title: string; word: string }> = {
  pdf: { title: "On this page", word: "page" },
  image: { title: "On this page", word: "page" },
  spreadsheet: { title: "On this sheet", word: "sheet" },
  csv: { title: "In this file", word: "file" },
};

/** The invoices on a page, or on all pages that a sheet is stored in. */
function OnPage({
  document,
  first,
  last,
}: {
  document: DocumentDetail;
  first: number;
  last: number;
}) {
  const { review: may } = useRights();
  const { typeIn } = useDocumentWork(document);
  const unfinished = isUnfinished(document.status);
  const invoices = useQuery({
    ...fewInvoicesQuery(document.id, { page_from: first, page_to: last }, MOST_INVOICES),
    refetchInterval: unfinished ? READING_MS : false,
  });
  const items = invoices.data?.items ?? [];
  const { title, word } = HERE[document.kind];
  const typeOneIn = may && !unfinished && (
    <Button busy={typeIn.isPending} onClick={() => typeIn.mutate(first)} className="self-start">
      {items.length ? "Type in another one" : "Type one in"}
    </Button>
  );

  let content: ReactNode;
  if (invoices.isError && !invoices.data) {
    content = <ProblemNote error={invoices.error} onRetry={() => void invoices.refetch()} />;
  } else if (!invoices.data) {
    content = (
      <>
        <Loading what="invoices" />
        <Blank className="h-19 bg-wash" />
      </>
    );
  } else if (items.length) {
    content = (
      <>
        <ul className="border border-rule-strong bg-paper">
          {items.map((invoice) => (
            <Found key={invoice.id} invoice={invoice} />
          ))}
        </ul>
        {invoices.data.more && <p>And more. All of them are listed under Invoices.</p>}
        {typeOneIn}
      </>
    );
  } else if (unfinished) {
    content = <p>Invoices are looked for as soon as the {word} was read.</p>;
  } else {
    content = (
      <>
        <p>No invoice was found here.</p>
        {typeOneIn}
      </>
    );
  }
  return (
    <section aria-label={title} className="flex flex-col gap-2">
      <h2 className="font-medium text-print">{title}</h2>
      {content}
    </section>
  );
}

function Found({ invoice }: { invoice: Invoice }) {
  return (
    <li className="border-rule border-b last:border-b-0">
      <Link
        href={`/review/${invoice.id}` as Route}
        className="flex flex-col gap-0.5 px-3 py-2 -outline-offset-2 hover:bg-wash"
      >
        <span className="truncate font-medium text-print">
          {invoice.invoice_number ?? "Without a number"}
        </span>
        <span className="truncate">{invoice.supplier_name}</span>
        <span className="text-print">
          <Money value={invoice.total} currency={invoice.currency} />
        </span>
        <Status look={INVOICE_STATUS[invoice.review_status]} className="self-start text-sm" />
      </Link>
    </li>
  );
}
