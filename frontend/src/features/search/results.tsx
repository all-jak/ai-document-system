"use client";

import type { Route } from "next";
import Link from "next/link";
import { Blank, Loading } from "@/components/blank";
import { FileIcon } from "@/components/file-icon";
import { Money } from "@/components/money";
import { INVOICE_STATUS, Status } from "@/components/status";
import type { FileKind, Hit } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { day, place } from "@/lib/format";
import { TYPES } from "@/lib/kind";
import { useRowLink } from "@/lib/use-row-link";

/** Date, total and state line up below each other, whatever is on their left. */
const COLUMNS = "md:grid md:grid-cols-[minmax(0,1fr)_7rem_10rem_10.5rem] md:gap-x-4";

export function Results({ hits, faded }: { hits: readonly Hit[]; faded: boolean }) {
  return (
    <ol
      aria-label="Results"
      className={cx("transition-opacity duration-150", faded && "opacity-60")}
    >
      {hits.map((hit) =>
        hit.record_id ? (
          <InvoiceFound key={hit.record_id} hit={hit} id={hit.record_id} />
        ) : (
          <PageFound key={`${hit.document_id} ${hit.page}`} hit={hit} />
        ),
      )}
    </ol>
  );
}

const row =
  "cursor-pointer border-rule border-b px-4 py-3 last:border-b-0 hover:bg-wash has-[a:focus-visible]:bg-wash";
const link = "font-medium hover:underline";

function InvoiceFound({ hit, id }: { hit: Hit; id: string }) {
  const address = `/review/${id}` as Route;
  const open = useRowLink(address);
  const { document_type: type } = hit;
  return (
    // biome-ignore lint/a11y/useKeyWithClickEvents: a larger target for the mouse, the link in it is for the keyboard
    <li onClick={open} className={row}>
      <div className={cx(COLUMNS, "flex flex-wrap items-center justify-between gap-x-4 gap-y-0.5")}>
        <p className="flex min-w-0 items-baseline gap-3 max-md:w-full">
          <Link
            href={address}
            prefetch={false}
            data-result
            className={cx(link, "shrink-0", hit.invoice_number ? "text-print" : "text-ink-strong")}
          >
            {hit.invoice_number ?? "Without a number"}
          </Link>{" "}
          <span className="truncate text-print">{hit.supplier_name}</span>
          {type && type !== "invoice" && (
            <span className="shrink-0 text-ink text-sm">{TYPES[type]}</span>
          )}
        </p>
        <span className="whitespace-nowrap text-print">
          {hit.invoice_date && day(hit.invoice_date)}
        </span>
        <span className="text-print md:text-right">
          <Money value={hit.total} currency={hit.currency} />
        </span>
        {hit.status && <Status look={INVOICE_STATUS[hit.status]} />}
      </div>
      <p className="mt-1 line-clamp-2 max-w-4xl break-words">
        <span className="mr-2 text-ink-strong">
          <FileIcon kind={hit.kind} size={15} className="mr-1 inline align-[-2px]" />
          {hit.filename} {place(hit)}
        </span>{" "}
        <Snippet hit={hit} />
      </p>
    </li>
  );
}

const NONE: Record<FileKind, string> = {
  pdf: "No invoice on this page",
  image: "No invoice on this page",
  spreadsheet: "No invoice on this sheet",
  csv: "No invoice in these rows",
};

function PageFound({ hit }: { hit: Hit }) {
  const address = `/documents/${hit.document_id}?page=${hit.page}` as Route;
  const open = useRowLink(address);
  return (
    // biome-ignore lint/a11y/useKeyWithClickEvents: a larger target for the mouse, the link in it is for the keyboard
    <li onClick={open} className={row}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4">
        <Link
          href={address}
          prefetch={false}
          data-result
          className={cx(link, "min-w-0 break-words text-print")}
        >
          <FileIcon kind={hit.kind} size={15} className="mr-1.5 inline align-[-2px]" />
          {hit.filename} {place(hit)}
        </Link>
        <span className="md:w-[10.5rem]">{NONE[hit.kind]}</span>
      </div>
      <p className="mt-1 line-clamp-2 max-w-4xl break-words">
        <Snippet hit={hit} />
      </p>
    </li>
  );
}

/** The words around what was found. Yellow would say that they need a look, so it is green. */
function Snippet({ hit }: { hit: Hit }) {
  return (
    <span className="text-print">
      {hit.snippet.map(({ text, match }, index) =>
        match ? (
          // biome-ignore lint/suspicious/noArrayIndexKey: the pieces of one text never move
          <mark key={index} className="bg-rail font-medium text-print">
            {text}
          </mark>
        ) : (
          text
        ),
      )}
    </span>
  );
}

export function ResultBlanks() {
  return (
    <>
      <Loading what="results" />
      {["w-3/5", "w-2/5", "w-1/2", "w-3/4", "w-2/5", "w-3/5"].map((width, index) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: these never change
        <div key={index} className="border-rule border-b px-4 py-3 last:border-b-0">
          <div className={cx(COLUMNS, "flex justify-between")}>
            <Blank className="h-5 w-56" />
            <Blank className="h-5 w-24 max-md:hidden" />
            <Blank className="h-5 w-24 justify-self-end" />
            <Blank className="h-5 w-32 max-md:hidden" />
          </div>
          <Blank className={cx("mt-1.5 h-4", width)} />
        </div>
      ))}
    </>
  );
}
