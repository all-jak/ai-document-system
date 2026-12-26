"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { Check } from "lucide-react";
import type { Route } from "next";
import Link from "next/link";
import { Blank, Loading } from "@/components/blank";
import { Empty, MoreButton, Sheet, td, th } from "@/components/list";
import { ProblemNote } from "@/components/problem-note";
import { comparisonsQuery } from "@/lib/api/queries";
import type { Comparison } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { ago, number, time } from "@/lib/format";
import { useRowLink } from "@/lib/use-row-link";

/** What was compared before. Every report stays as it was at the time. */
export function Earlier({ mayCompare }: { mayCompare: boolean }) {
  const reports = useInfiniteQuery(comparisonsQuery);
  const listed = reports.data?.pages.flatMap(({ items }) => items);
  if (reports.isError && !listed) {
    return <ProblemNote error={reports.error} onRetry={() => void reports.refetch()} />;
  }
  return (
    <Sheet>
      {!listed ? (
        <Blanks />
      ) : listed.length ? (
        <table className="w-full table-fixed">
          <thead className="border-rule-strong border-b">
            <tr>
              <th scope="col" className={cx(th, "pl-4")}>
                Files
              </th>
              <th scope="col" className={cx(th, "hidden w-2/5 md:table-cell")}>
                Result
              </th>
              <th scope="col" className={cx(th, "w-28")}>
                Compared
              </th>
            </tr>
          </thead>
          <tbody>
            {listed.map((report) => (
              <Row key={report.id} report={report} />
            ))}
          </tbody>
        </table>
      ) : (
        <Empty title="No cross-check yet">
          <p>
            {mayCompare
              ? "Put the invoices on one side, and the ledger or the supplier’s copies on the other. What differs, and what only one side has, is then listed here."
              : "As soon as somebody has compared two sets of files, the result can be seen here."}
          </p>
        </Empty>
      )}
      <MoreButton query={reports} what="cross-checks" />
    </Sheet>
  );
}

function Row({ report }: { report: Comparison }) {
  const address = `/cross-check/${report.id}` as Route;
  const open = useRowLink(address);
  return (
    <tr
      onClick={open}
      className="cursor-pointer border-rule border-b last:border-b-0 hover:bg-wash"
    >
      <td className={cx(td, "pl-4")}>
        <Link
          href={address}
          prefetch={false}
          className="break-words font-medium text-print hover:underline"
        >
          {report.name}
        </Link>
        <span className="mt-0.5 block md:hidden">
          <Outcome report={report} />
        </span>
      </td>
      <td className={cx(td, "hidden md:table-cell")}>
        <Outcome report={report} />
      </td>
      <td className={cx(td, "whitespace-nowrap")}>
        <time dateTime={report.created_at} title={time(report.created_at)}>
          {ago(report.created_at)}
        </time>
      </td>
    </tr>
  );
}

function Outcome({ report: { summary } }: { report: Comparison }) {
  const { matched, mismatched, left_only, right_only } = summary;
  const alone = left_only + right_only;
  if (!mismatched && !alone) {
    return (
      <span className="flex items-center gap-1.5">
        <Check aria-hidden size={15} strokeWidth={2} className="shrink-0" />
        All {number(matched)} equal
      </span>
    );
  }
  const parts = [
    mismatched > 0 && (
      <span key="differ" className="font-medium text-wrong">
        {number(mismatched)} {mismatched === 1 ? "differs" : "differ"}
      </span>
    ),
    alone > 0 && (
      <span key="alone" className="font-medium text-wrong">
        {number(alone)} only on one side
      </span>
    ),
    matched > 0 && <span key="equal">{number(matched)} equal</span>,
  ].filter((part) => part !== false);
  return (
    <span className="figures">
      {parts.map((part, index) => (
        <span key={part.key}>
          {index > 0 && ", "}
          {part}
        </span>
      ))}
    </span>
  );
}

function Blanks() {
  return (
    <>
      <Loading what="cross-checks" />
      {["w-72", "w-56", "w-64"].map((width) => (
        <div
          key={width}
          className="flex items-center border-rule border-b px-4 py-3 last:border-b-0"
        >
          <Blank className={cx("h-5 max-w-full", width)} />
        </div>
      ))}
    </>
  );
}
