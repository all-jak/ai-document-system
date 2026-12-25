"use client";

import { type UseQueryResult, useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import type { Route } from "next";
import Link from "next/link";
import { type ReactNode, useState } from "react";
import { Blank, Loading } from "@/components/blank";
import { buttonClass } from "@/components/button";
import { Empty } from "@/components/list";
import { Notice } from "@/components/notice";
import { ProblemNote } from "@/components/problem-note";
import { Viewer } from "@/features/pages/viewer";
import { isProblem } from "@/lib/api/client";
import { documentQuery, invoiceQuery } from "@/lib/api/queries";
import type { ComparedInvoice, InvoiceDetail } from "@/lib/api/types";
import { marksOn, type Where } from "./compared";

const isGone = (error: unknown) => isProblem(error) && error.status === 404;

/** The file of one side, open where the chosen value stands. */
export function Original({
  compared,
  invoice,
  differing,
  chosen,
  active,
  onActive,
  ahead,
}: {
  compared: ComparedInvoice;
  invoice: UseQueryResult<InvoiceDetail>;
  /** The names of the values that aren't the same on the other side. */
  differing: readonly string[];
  /** What was chosen last. The same value chosen again is a new object. */
  chosen: Where;
  /** What that is called on this side. */
  active: string | null;
  onActive: (name: string) => void;
  /** The invoice that will probably be looked at next. */
  ahead: ComparedInvoice | null;
}) {
  const { document_id: id, filename } = compared;
  const file = useQuery(documentQuery(id));
  useQuery({ ...invoiceQuery(ahead?.record_id ?? ""), enabled: ahead !== null });
  /** Where somebody has turned to by hand since. */
  const [turned, setTurned] = useState<{ to: number; after: Where } | null>(null);
  const marks = invoice.data ? marksOn(invoice.data, differing) : [];
  const lit = marks.find(({ name }) => name === active);
  const page = turned?.after === chosen ? turned.to : (lit?.page ?? compared.page);

  if (isGone(file.error)) {
    return (
      <Side name={filename}>
        <Empty title={`${filename} has been deleted since.`}>
          <p>What was in it when the files were compared can still be read above.</p>
        </Empty>
      </Side>
    );
  }
  return (
    <Side name={filename}>
      {isGone(invoice.error) && (
        <Notice look="look" className="border-x-0 border-t-0">
          This file has been read again since, so the values can’t be marked in it.
        </Notice>
      )}
      <div className="min-h-0 flex-1">
        {file.data ? (
          <Viewer
            kind={file.data.kind}
            documentId={id}
            page={page}
            pages={file.data.page_count ?? 1}
            onPage={(to) => setTurned({ to, after: chosen })}
            marks={marks}
            active={active}
            onActive={onActive}
            beside
            ahead={
              ahead?.document_id === id
                ? { documentId: id, kind: file.data.kind, page: ahead.page }
                : undefined
            }
          />
        ) : file.isError ? (
          <div className="p-5">
            <ProblemNote error={file.error} onRetry={() => void file.refetch()} />
          </div>
        ) : (
          <div className="h-full p-5">
            <Loading what={filename} />
            <Blank className="h-full bg-wash" />
          </div>
        )}
      </div>
    </Side>
  );
}

/** Stands in for the file of a side that doesn't have the invoice. */
export function Missing({ name, other }: { name: string; other: ComparedInvoice | null }) {
  const wanted = other?.invoice_number;
  return (
    <Side name={name}>
      <Empty
        title={`Not in ${name}`}
        action={
          wanted && (
            <Link
              href={`/search?q=${encodeURIComponent(wanted)}` as Route}
              className={buttonClass()}
            >
              <Search aria-hidden size={17} strokeWidth={1.9} />
              Search all files
            </Link>
          )
        }
      >
        <p>
          No invoice here has {wanted ? `the number ${wanted}, or ` : ""}the same supplier, date and
          total.
        </p>
      </Empty>
    </Side>
  );
}

function Side({ name, children }: { name: string; children: ReactNode }) {
  return (
    <section
      aria-label={name}
      className="flex h-[70dvh] min-w-0 flex-col border-rule-strong max-lg:border-b lg:h-auto lg:min-h-0 lg:odd:border-r"
    >
      <h2 className="break-words px-4 pt-3 font-medium lg:sr-only">{name}</h2>
      {children}
    </section>
  );
}
