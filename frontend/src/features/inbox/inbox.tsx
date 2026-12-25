"use client";

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { ClipboardCheck, Search, Upload } from "lucide-react";
import type { Route } from "next";
import Link from "next/link";
import { useRef, useState } from "react";
import { Blank, Loading } from "@/components/blank";
import { Button, buttonClass } from "@/components/button";
import { FileIcon } from "@/components/file-icon";
import { FilterTabs } from "@/components/filter-tabs";
import { Empty, MoreButton, Sheet, td, th } from "@/components/list";
import { Money } from "@/components/money";
import { PageMarks } from "@/components/page-marks";
import { ProblemNote } from "@/components/problem-note";
import { DOCUMENT_STATUS, Status } from "@/components/status";
import { usePolling } from "@/features/live/live";
import { isUnfinished } from "@/features/live/progress";
import { useRights } from "@/features/session/me";
import { UploadStrip } from "@/features/upload/upload-strip";
import { documentsQuery, statsQuery } from "@/lib/api/queries";
import type { Document, DocumentStatus } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { ago, count, number, time } from "@/lib/format";
import { isWorkbook } from "@/lib/kind";
import { useDebounced } from "@/lib/use-debounced";
import { useQueryState } from "@/lib/use-query-state";
import { inside, unreadIn } from "./inside";

type View = "all" | "review" | "reading" | "failed" | "done";

const VIEWS: Record<View, { text: string; status: DocumentStatus[] }> = {
  all: { text: "All", status: [] },
  review: { text: "Needs review", status: ["needs_review"] },
  reading: { text: "Being read", status: ["queued", "processing"] },
  failed: { text: "Failed", status: ["failed"] },
  done: { text: "Done", status: ["completed"] },
};

export function Inbox() {
  const { review: may } = useRights();
  const picker = useRef<HTMLInputElement>(null);
  const stats = useQuery(statsQuery);
  const waiting = stats.data?.records.needs_review ?? 0;

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5 px-4 py-6 sm:px-8">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="font-semibold text-2xl">Inbox</h1>
        {may && (
          <div className="flex gap-2">
            <Button icon={Upload} onClick={() => picker.current?.click()}>
              Upload
            </Button>
            {waiting > 0 && (
              <Link href="/review" className={buttonClass({ look: "solid" })}>
                <ClipboardCheck aria-hidden size={17} strokeWidth={1.9} />
                Review {count(waiting, "invoice")}
              </Link>
            )}
          </div>
        )}
      </header>
      {may && <UploadStrip picker={picker} />}
      <Documents counts={stats.data?.documents} mayUpload={may} />
    </div>
  );
}

function Documents({
  counts,
  mayUpload,
}: {
  counts: Record<string, number> | undefined;
  mayUpload: boolean;
}) {
  const [params, setParams] = useQueryState();
  const wanted = params.get("show") ?? "all";
  const view: View = wanted in VIEWS ? (wanted as View) : "all";
  const [name, setName] = useState(params.get("file") ?? "");
  const filename = useDebounced(name.trim(), 250);
  const status = VIEWS[view].status;
  const documents = useInfiniteQuery({
    ...documentsQuery({
      status: status.length ? status : undefined,
      filename: filename || undefined,
    }),
    refetchInterval: usePolling(true),
  });
  const items = documents.data?.pages.flatMap((page) => page.items) ?? [];

  const total = (of: readonly DocumentStatus[]) =>
    counts && of.reduce((sum, each) => sum + (counts[each] ?? 0), 0);
  const tabs = Object.entries(VIEWS).map(([value, { text, status: of }]) => ({
    value: value as View,
    text,
    count: total(of.length ? of : (Object.keys(DOCUMENT_STATUS) as DocumentStatus[])),
  }));

  return (
    <section aria-label="Documents" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <FilterTabs
          label="Show"
          options={tabs}
          value={view}
          onChange={(next) => setParams({ show: next === "all" ? null : next })}
        />
        <label className="flex h-9 w-full items-center gap-2 rounded-box border border-rule-strong bg-paper px-3 focus-within:outline-2 focus-within:outline-ink-strong sm:w-64">
          <Search aria-hidden size={16} className="shrink-0 text-ink" />
          <span className="sr-only">Find a file by name</span>
          <input
            type="search"
            value={name}
            placeholder="Find a file by name"
            onChange={(event) => {
              setName(event.target.value);
              setParams({ file: event.target.value.trim() }, "replace");
            }}
            className="w-full min-w-0 bg-transparent text-print outline-none focus-visible:outline-none pointer-coarse:text-md"
          />
        </label>
      </div>

      {documents.isError && !items.length ? (
        <ProblemNote error={documents.error} onRetry={() => void documents.refetch()} />
      ) : (
        <Sheet>
          {documents.isPending ? (
            <TableOfBlanks />
          ) : items.length ? (
            <>
              <Table items={items} faded={documents.isPlaceholderData} />
              <MoreButton query={documents} what="files" />
            </>
          ) : (
            <Nothing view={view} filename={filename} mayUpload={mayUpload} />
          )}
        </Sheet>
      )}
    </section>
  );
}

/** Where there is little room, what is inside a file stands below its name. */
const row = "max-md:grid max-md:grid-cols-[minmax(0,1fr)_9.25rem]";
const PLACES = {
  file: "pl-4 md:w-[30%] md:max-w-0 max-md:self-center",
  inside: "md:w-[32%] md:max-w-0 max-md:row-start-2 max-md:pt-0 max-md:pl-[2.6rem] max-md:text-sm",
  state: "md:w-px max-md:col-start-2 max-md:row-start-1 max-md:row-span-2 max-md:self-center",
  // How far a file has come takes more words than a state, so it gets the whole width.
  progress: "md:w-px max-md:col-span-2 max-md:row-start-3 max-md:pt-0 max-md:pl-[2.6rem]",
};

function Head() {
  return (
    <thead className="border-rule-strong border-b max-md:block">
      <tr className={row}>
        <th scope="col" className={cx(th, "pl-4")}>
          File
        </th>
        <th scope="col" className={cx(th, "max-md:sr-only")}>
          What’s inside
        </th>
        <th scope="col" className={cx(th, "hidden text-right lg:table-cell")}>
          Pages
        </th>
        <th scope="col" className={cx(th, "hidden text-right lg:table-cell")}>
          Total
        </th>
        <th scope="col" className={th}>
          State
        </th>
        <th scope="col" className={cx(th, "hidden pr-4 text-right md:table-cell")}>
          Uploaded
        </th>
      </tr>
    </thead>
  );
}

function Table({ items, faded }: { items: Document[]; faded: boolean }) {
  return (
    <table
      className={cx("w-full transition-opacity duration-150 max-md:block", faded && "opacity-60")}
    >
      <Head />
      <tbody className="max-md:block">
        {items.map((document) => (
          <Row key={document.id} document={document} />
        ))}
      </tbody>
    </table>
  );
}

function Row({ document }: { document: Document }) {
  const content = inside(document);
  const unread = unreadIn(document);
  const only = document.records === 1 ? document.first_record : null;
  const failed = document.status === "failed";
  const unfinished = isUnfinished(document.status);
  return (
    <tr className={cx(row, "border-rule border-b last:border-b-0 hover:bg-wash")}>
      <td className={cx(td, PLACES.file, unfinished && "max-md:col-span-2")}>
        <Link
          href={`/documents/${document.id}`}
          className="flex items-center gap-2 font-medium text-print hover:underline"
        >
          <FileIcon kind={document.kind} />
          <span className="truncate" title={document.filename}>
            {document.filename}
          </span>
        </Link>
      </td>
      <td className={cx(td, PLACES.inside, !content.text && !unread && "max-md:hidden")}>
        {/* Two links below each other need the height of a fingertip. */}
        <span className={cx("flex flex-wrap gap-x-3", unread && "max-md:leading-6")}>
          {content.href ? (
            <Link
              href={content.href as Route}
              className="max-w-full truncate text-print hover:underline"
              title={content.text}
            >
              {content.text}
            </Link>
          ) : (
            <span
              className={cx("max-w-full md:truncate", failed ? "text-wrong" : "text-ink-strong")}
              title={content.text}
            >
              {content.text}
            </span>
          )}
          {unread && (
            <Link href={unread.href as Route} className="text-wrong hover:underline">
              {unread.text}
            </Link>
          )}
        </span>
      </td>
      <td className={cx(td, "hidden text-right lg:table-cell")}>
        {document.page_count !== null && !isWorkbook(document.kind) && number(document.page_count)}
      </td>
      <td className={cx(td, "hidden text-right text-print lg:table-cell")}>
        <Money value={only?.total ?? null} currency={only?.currency ?? null} />
      </td>
      <td className={cx(td, unfinished ? PLACES.progress : PLACES.state)}>
        {unfinished ? (
          <PageMarks document={document} />
        ) : (
          <Status look={DOCUMENT_STATUS[document.status]} />
        )}
      </td>
      <td className={cx(td, "hidden w-px whitespace-nowrap pr-4 text-right md:table-cell")}>
        <time
          dateTime={document.uploaded_at}
          title={`${time(document.uploaded_at)}${document.uploaded_by ? `, by ${document.uploaded_by}` : ""}`}
        >
          {ago(document.uploaded_at)}
        </time>
      </td>
    </tr>
  );
}

const WIDTHS = ["w-40", "w-56", "w-48", "w-36", "w-52", "w-44", "w-60", "w-40"];

function TableOfBlanks() {
  return (
    <>
      <Loading what="files" />
      <table className="w-full max-md:block">
        <Head />
        <tbody className="max-md:block">
          {WIDTHS.map((width, index) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: these never change
            <tr key={index} className={cx(row, "border-rule border-b last:border-b-0")}>
              <td className={cx(td, PLACES.file)}>
                <Blank className={cx("h-5 max-w-full", width)} />
              </td>
              <td className={cx(td, PLACES.inside)}>
                <Blank className="h-5 w-3/5" />
              </td>
              <td className={cx(td, "hidden lg:table-cell")}>
                <Blank className="ml-auto h-5 w-6" />
              </td>
              <td className={cx(td, "hidden lg:table-cell")}>
                <Blank className="ml-auto h-5 w-24" />
              </td>
              <td className={cx(td, PLACES.state)}>
                <Blank className="h-5 w-28" />
              </td>
              <td className={cx(td, "hidden pr-4 md:table-cell")}>
                <Blank className="ml-auto h-5 w-16" />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function Nothing({
  view,
  filename,
  mayUpload,
}: {
  view: View;
  filename: string;
  mayUpload: boolean;
}) {
  if (filename) {
    return (
      <Empty title={`No file name contains “${filename}”`}>
        <p>
          To look for a supplier, an invoice number or words on a page, use{" "}
          <Link
            href={`/search?q=${encodeURIComponent(filename)}`}
            className="font-medium underline hover:no-underline"
          >
            the search
          </Link>
          .
        </p>
      </Empty>
    );
  }
  switch (view) {
    case "review":
      return (
        <Empty title="Nothing needs a review">
          <p>Files with a value that is missing, unclear or doesn’t add up are listed here.</p>
        </Empty>
      );
    case "reading":
      return (
        <Empty title="Nothing is being read">
          <p>New files are read as soon as they are uploaded, several at a time.</p>
        </Empty>
      );
    case "failed":
      return (
        <Empty title="Nothing has failed">
          <p>Files that are damaged or locked with a password are listed here, with the reason.</p>
        </Empty>
      );
    case "done":
      return (
        <Empty title="Nothing is done yet">
          <p>Files move here once every invoice in them has passed the checks or was approved.</p>
        </Empty>
      );
    default:
      return (
        <Empty title="No files yet">
          {mayUpload ? (
            <p>
              Drop a PDF, a scan or a workbook into this window. Every invoice in it is read, its
              sums are checked, and what needs a person is marked. A file with a thousand pages is
              fine.
            </p>
          ) : (
            <p>Files appear here as soon as somebody uploads one.</p>
          )}
        </Empty>
      );
  }
}
