"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronRight } from "lucide-react";
import { useState } from "react";
import { Blank, Loading } from "@/components/blank";
import { ProblemNote } from "@/components/problem-note";
import { invoiceHistoryQuery } from "@/lib/api/queries";
import type { InvoiceDetail, Step } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { count, time } from "@/lib/format";
import { type Became, changesOf } from "./changes";

const DEEDS: Record<Step["action"], string> = {
  added: "added this invoice by hand",
  corrected: "corrected it",
  approved: "approved it",
  rejected: "set it aside",
  open: "reopened it",
};

/** Who changed what. Loaded when somebody wants to know. */
export function History({ invoice }: { invoice: InvoiceDetail }) {
  const [open, setOpen] = useState(false);
  return (
    <details className="group" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="-ml-0.5 flex w-fit list-none items-center gap-1 py-1 font-medium hover:underline [&::-webkit-details-marker]:hidden">
        <ChevronRight
          aria-hidden
          size={16}
          strokeWidth={2}
          className="transition-transform duration-150 ease-out group-open:rotate-90"
        />
        History
      </summary>
      {open && <Steps invoice={invoice} />}
    </details>
  );
}

function Steps({ invoice }: { invoice: InvoiceDetail }) {
  const history = useQuery(invoiceHistoryQuery(invoice.id));
  if (history.isError) {
    return <ProblemNote error={history.error} onRetry={() => void history.refetch()} />;
  }
  if (!history.data) {
    return (
      <>
        <Loading what="the history" />
        <Blank className="mt-2 h-5 w-64" />
      </>
    );
  }
  return (
    <ol className="mt-1 flex flex-col gap-3">
      {history.data.map((step) => (
        <li key={`${step.at} ${step.action}`}>
          <p>
            {step.reason ? (
              `Reopened because ${step.reason}`
            ) : (
              <>
                <span className="font-medium text-pen">{step.user ?? "Somebody"}</span>{" "}
                {DEEDS[step.action]}
              </>
            )}
            , {time(step.at)}
          </p>
          <Changes all={changesOf(step.changes, invoice.currency)} />
        </li>
      ))}
      {invoice.model && (
        <li>
          Read by {invoice.model}, {time(invoice.created_at)}
        </li>
      )}
    </ol>
  );
}

/** People change a few values at a time, but another system may have replaced everything. */
const MOST = 50;

function Changes({ all }: { all: readonly Became[] }) {
  if (!all.length) return null;
  const row = "border-rule border-b py-1 text-sm";
  return (
    <ul className="mt-1 border-rule border-t">
      {all.slice(0, MOST).map((one) => (
        <li
          key={`${one.label} ${one.to === null}`}
          className={cx("grid grid-cols-[8rem_minmax(0,1fr)] gap-2", row)}
        >
          <span className="text-ink">{one.label}</span>
          <span className="min-w-0 break-words">
            <Change {...one} />
          </span>
        </li>
      ))}
      {all.length > MOST && <li className={row}>And {count(all.length - MOST, "more change")}</li>}
    </ul>
  );
}

function Change({ from, to }: Became) {
  const before = <span className="text-print">{from}</span>;
  const now = <span className="font-medium text-pen">{to}</span>;
  if (from === null && to === null) return "Confirmed to be empty";
  if (from === null) return <>{now} was added</>;
  if (to === null) return <>{before} was removed</>;
  if (from === to) return <>{now} was confirmed</>;
  return (
    <>
      {before} became {now}
    </>
  );
}
