"use client";

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useWindowVirtualizer } from "@tanstack/react-virtual";
import type { Route } from "next";
import Link from "next/link";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Blank, Loading } from "@/components/blank";
import { type FilterOption, FilterTabs } from "@/components/filter-tabs";
import { Empty, Sheet, th } from "@/components/list";
import { Money } from "@/components/money";
import { ProblemNote } from "@/components/problem-note";
import { INVOICE_STATUS, Status } from "@/components/status";
import { isUnfinished } from "@/features/live/progress";
import { sheetsOf } from "@/features/pages/sheet";
import { documentInvoicesQuery, pagesQuery } from "@/lib/api/queries";
import type { DocumentDetail, FileKind, Invoice, ReviewStatus } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { day, number } from "@/lib/format";
import { isWorkbook } from "@/lib/kind";
import { useQueryState } from "@/lib/use-query-state";
import { useRowLink } from "@/lib/use-row-link";
import { READING_MS } from "./reading";

/** Every row is this high, so that it is known where each one is without measuring. */
const ROW = 48;
const cell = "px-3 align-middle";
/** So many rows before the end of what is loaded, the next ones are asked for. */
const AHEAD = 60;

type Shown = ReviewStatus | "all";
/** The columns that say where in the file an invoice is. */
type Places = { page?: boolean; sheet?: boolean; row?: boolean };

/** The invoices in a file. A ledger can have thousands, so only the rows on screen exist. */
export function InvoicesTab({ document }: { document: DocumentDetail }) {
  const [params, setParams] = useQueryState();
  const wanted = params.get("status") ?? "all";
  const status = wanted in INVOICE_STATUS ? (wanted as ReviewStatus) : null;
  const unfinished = isUnfinished(document.status);
  /** The file may know of more than this list, which was asked for before they were found. */
  const expected = { all: document.records, needs_review: document.waiting }[wanted] ?? 0;
  const invoices = useInfiniteQuery({
    ...documentInvoicesQuery(document.id, status),
    refetchInterval: ({ state }) => {
      const pages = state.data?.pages ?? [];
      // Whoever has scrolled far down gets the rest when it is all there.
      const growing = unfinished && pages.length < 3;
      return growing || (expected > 0 && !pages[0]?.items.length) ? READING_MS : false;
    },
  });
  const items = invoices.data?.pages.flatMap((page) => page.items) ?? [];
  const places = usePlaces(document, items[0]);

  const options: FilterOption<Shown>[] = [
    { value: "all", text: "All", count: document.records },
    { value: "needs_review", text: INVOICE_STATUS.needs_review.text, count: document.waiting },
    { value: "passed", text: INVOICE_STATUS.passed.text },
    { value: "approved", text: INVOICE_STATUS.approved.text },
    { value: "rejected", text: INVOICE_STATUS.rejected.text },
  ];

  if (invoices.isError && !items.length) {
    return <ProblemNote error={invoices.error} onRetry={() => void invoices.refetch()} />;
  }
  return (
    <div className="flex flex-col gap-3">
      {document.records > 1 && (
        <FilterTabs
          label="Show"
          options={options}
          value={status ?? "all"}
          onChange={(next) => setParams({ status: next === "all" ? null : next })}
        />
      )}
      <Sheet>
        {invoices.isPending || (expected > 0 && !items.length) ? (
          <Blanks places={places} />
        ) : items.length ? (
          <>
            <Table
              items={items}
              places={places}
              faded={invoices.isPlaceholderData}
              more={invoices.hasNextPage}
              onMore={() => !invoices.isFetchingNextPage && void invoices.fetchNextPage()}
            />
            {invoices.isFetchNextPageError && (
              <ProblemNote
                error={invoices.error}
                onRetry={() => void invoices.fetchNextPage()}
                className="border-x-0 border-b-0"
              />
            )}
          </>
        ) : (
          <Nothing document={document} status={status} />
        )}
      </Sheet>
    </div>
  );
}

/** Entries of a list come before anything else in a workbook, so the first one tells enough. */
function usePlaces({ id, kind, page_count }: DocumentDetail, first?: Invoice): Places {
  const pages = useQuery({ ...pagesQuery(id), enabled: kind === "spreadsheet" });
  if (!isWorkbook(kind)) return { page: (page_count ?? 0) > 1 };
  return { sheet: sheetsOf(pages.data ?? []).length > 1, row: Boolean(first?.row) };
}

function Table({
  items,
  places,
  faded,
  more,
  onMore,
}: {
  items: Invoice[];
  places: Places;
  faded: boolean;
  more: boolean;
  onMore: () => void;
}) {
  "use no memo"; // The virtualizer changes without telling React, which would be remembered away.
  const body = useRef<HTMLTableSectionElement>(null);
  const [top, setTop] = useState(0);
  const rows = useWindowVirtualizer({
    count: items.length,
    estimateSize: () => ROW,
    overscan: 12,
    scrollMargin: top,
  });
  const shown = rows.getVirtualItems();
  const first = shown[0];
  const last = shown.at(-1);

  // What is above the table can change its height, so this is measured every time.
  useLayoutEffect(() => {
    const now = body.current?.getBoundingClientRect().top ?? 0;
    setTop(Math.round(now + window.scrollY));
  });

  const near = more && (last?.index ?? 0) > items.length - AHEAD;
  // biome-ignore lint/correctness/useExhaustiveDependencies: asked again whenever more rows came
  useEffect(() => {
    if (near) onMore();
  }, [near, items.length]);

  return (
    <table
      aria-rowcount={more ? -1 : items.length + 1}
      className={cx("w-full table-fixed transition-opacity duration-150", faded && "opacity-60")}
    >
      <Head places={places} />
      <tbody ref={body}>
        <Space height={first ? first.start - top : 0} />
        {shown.map(({ index }) => {
          const invoice = items[index];
          return (
            invoice && <Row key={invoice.id} invoice={invoice} index={index} places={places} />
          );
        })}
        <Space height={last ? rows.getTotalSize() - (last.end - top) : 0} />
      </tbody>
    </table>
  );
}

/** Stands for the rows that aren't on screen. */
function Space({ height }: { height: number }) {
  if (height <= 0) return null;
  return (
    <tr aria-hidden style={{ height }}>
      <td />
    </tr>
  );
}

const onlyWide = "hidden lg:table-cell";

function Head({ places }: { places: Places }) {
  return (
    <thead className="border-rule-strong border-b">
      <tr>
        <th scope="col" className={cx(th, "pl-4 md:w-[20%]")}>
          Number
        </th>
        <th scope="col" className={cx(th, "hidden md:table-cell")}>
          Supplier
        </th>
        <th scope="col" className={cx(th, onlyWide, "w-32")}>
          Date
        </th>
        {places.page && (
          <th scope="col" className={cx(th, onlyWide, "w-24 text-right")}>
            Page
          </th>
        )}
        {places.sheet && (
          <th scope="col" className={cx(th, onlyWide, "w-36")}>
            Sheet
          </th>
        )}
        {places.row && (
          <th scope="col" className={cx(th, onlyWide, "w-20 text-right")}>
            Row
          </th>
        )}
        <th scope="col" className={cx(th, "w-36 max-sm:pr-0 text-right sm:w-44")}>
          Total
        </th>
        <th scope="col" className={cx(th, "w-12 sm:w-48")}>
          <span className="max-sm:sr-only">State</span>
        </th>
      </tr>
    </thead>
  );
}

function Row({ invoice, index, places }: { invoice: Invoice; index: number; places: Places }) {
  const address = `/review/${invoice.id}` as Route;
  const open = useRowLink(address);
  return (
    <tr
      aria-rowindex={index + 2}
      onClick={open}
      style={{ height: ROW }}
      className="cursor-pointer border-rule border-b last:border-b-0 hover:bg-wash"
    >
      <td className={cx(cell, "pl-4")}>
        <Link
          href={address}
          prefetch={false}
          className={cx(
            "block truncate font-medium hover:underline",
            invoice.invoice_number ? "text-print" : "text-ink-strong",
          )}
        >
          {invoice.invoice_number ?? "Without a number"}
        </Link>
        <span className="block truncate text-sm md:hidden">{invoice.supplier_name}</span>
      </td>
      <td className={cx(cell, "hidden truncate text-print md:table-cell")}>
        {invoice.supplier_name}
      </td>
      <td className={cx(cell, onlyWide, "whitespace-nowrap text-print")}>
        {invoice.invoice_date && day(invoice.invoice_date)}
      </td>
      {places.page && <td className={cx(cell, onlyWide, "text-right")}>{pagesOf(invoice)}</td>}
      {places.sheet && <td className={cx(cell, onlyWide, "truncate")}>{invoice.sheet}</td>}
      {places.row && <td className={cx(cell, onlyWide, "text-right figures")}>{invoice.row}</td>}
      <td className={cx(cell, "text-right text-print max-sm:pr-0")}>
        <Money value={invoice.total} currency={invoice.currency} />
      </td>
      <td className={cell}>
        <Status look={INVOICE_STATUS[invoice.review_status]} iconOnPhones />
      </td>
    </tr>
  );
}

function pagesOf({ first_page: first, last_page: last }: Invoice): string {
  return first === last ? number(first) : `${number(first)}–${number(last)}`;
}

function Nothing({ document, status }: { document: DocumentDetail; status: ReviewStatus | null }) {
  if (isUnfinished(document.status)) {
    return (
      <Empty title="Nothing found yet">
        <p>Invoices are listed here one by one while the file is being read.</p>
      </Empty>
    );
  }
  if (document.status === "failed") {
    return (
      <Empty title="Nothing was read from this file">
        <p>
          The reason is given above. Try again when it has been put right. If the file itself is
          damaged, upload a better copy.
        </p>
      </Empty>
    );
  }
  if (status && document.records) {
    return (
      <Empty title={status === "needs_review" ? "Nothing is waiting here" : "None of them"}>
        <p>{REASONS[status]}</p>
      </Empty>
    );
  }
  return (
    <Empty title="No invoice was found in this file">
      <p>
        Its text can still be found with the search. If there is an invoice after all,{" "}
        {TYPE_IN[document.kind]}.
      </p>
    </Empty>
  );
}

const TYPE_IN: Record<FileKind, string> = {
  pdf: "open its page under Pages and type it in",
  image: "open its page under Pages and type it in",
  spreadsheet: "open its sheet under Sheets and type it in",
  csv: "type it in under Content",
};

const REASONS: Record<ReviewStatus, string> = {
  needs_review: "Every invoice in this file has passed its checks or was decided on.",
  passed: "No invoice in this file has passed all checks without somebody’s decision.",
  approved: "Nobody has approved an invoice in this file yet.",
  rejected: "Nobody has set an invoice in this file aside.",
};

function Blanks({ places }: { places: Places }) {
  return (
    <>
      <Loading what="invoices" />
      <table className="w-full table-fixed">
        <Head places={places} />
        <tbody>
          {["w-24", "w-20", "w-28", "w-16"].map((width) => (
            <tr
              key={width}
              style={{ height: ROW }}
              className="border-rule border-b last:border-b-0"
            >
              <td className={cx(cell, "pl-4")}>
                <Blank className={cx("h-5", width)} />
              </td>
              <td className={cx(cell, "hidden md:table-cell")}>
                <Blank className="h-5 w-48" />
              </td>
              <td className={cx(cell, onlyWide)}>
                <Blank className="h-5 w-24" />
              </td>
              {places.page && (
                <td className={cx(cell, onlyWide)}>
                  <Blank className="ml-auto h-5 w-6" />
                </td>
              )}
              {places.sheet && <td className={onlyWide} />}
              {places.row && <td className={onlyWide} />}
              <td className={cell}>
                <Blank className="ml-auto h-5 w-24" />
              </td>
              <td className={cell}>
                <Blank className="h-5 sm:w-32" />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
