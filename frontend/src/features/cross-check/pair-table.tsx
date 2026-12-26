"use client";

import { Check } from "lucide-react";
import type { Route } from "next";
import Link from "next/link";
import { Blank, Loading } from "@/components/blank";
import type { ComparedInvoice, ComparisonDetail, Pair } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { place } from "@/lib/format";
import { useRowLink } from "@/lib/use-row-link";
import { gapOf, labelFor, type Parts, type Shown, saidBy, sideName, written } from "./compared";
import { Gap, Line, Marked, SideBySide, underAmount } from "./side-by-side";

type Report = Pick<ComparisonDetail, "id" | "left" | "right">;

const LABEL = "Invoices side by side";

/** Invoice by invoice what both sides say, with every value that isn't the same. */
export function PairTable({
  report,
  pairs,
  show,
  faded,
}: {
  report: Report;
  pairs: readonly Pair[];
  show: Shown;
  faded: boolean;
}) {
  return (
    <SideBySide
      label={LABEL}
      what="Invoice"
      left={sideName(report.left)}
      right={sideName(report.right)}
      className={cx("transition-opacity duration-150", faded && "opacity-60")}
    >
      {pairs.map((pair) => (
        <PairLines key={pair.position} report={report} pair={pair} show={show} />
      ))}
    </SideBySide>
  );
}

const together =
  "border-rule border-b last:border-b-0 max-md:block max-md:py-2 md:[&>:first-child>*]:pt-3 md:[&>:last-child>*]:pb-3";

function PairLines({ report, pair, show }: { report: Report; pair: Pair; show: Shown }) {
  const { left, right, differences, matched_on: reason } = pair;
  const address = `/cross-check/${report.id}/pair?at=${pair.position}&show=${show}` as Route;
  const open = useRowLink(address);
  const currencies = [left?.currency ?? null, right?.currency ?? null] as const;
  const total = differences.find(({ field }) => field === "total");
  const [ours, theirs] = total ? saidBy(total, currencies) : [null, null];
  const number = left?.invoice_number ?? right?.invoice_number;

  return (
    // biome-ignore lint/a11y/useKeyWithClickEvents: a larger target for the mouse, the link in it is for the keyboard
    <tbody onClick={open} className={cx(together, "cursor-pointer hover:bg-wash")}>
      <Line
        group
        label={
          <>
            <span className="block lg:flex lg:items-baseline lg:gap-4">
              <Link
                href={address}
                prefetch={false}
                className={cx(
                  "break-words font-medium hover:underline lg:w-32 lg:shrink-0",
                  number ? "text-print" : "text-ink-strong",
                )}
              >
                {number ?? "Without a number"}
              </Link>{" "}
              <span className="block min-w-0 break-words max-lg:text-sm">
                {left?.supplier_name ?? right?.supplier_name}
              </span>
            </span>
            {reason && reason !== "invoice number" && (
              <span className="block text-ink text-sm">Paired by {reason}</span>
            )}
          </>
        }
        left={<Side invoice={left} total={ours} severalFiles={report.left.length > 1} />}
        right={<Side invoice={right} total={theirs} severalFiles={report.right.length > 1} />}
        gap={
          total?.delta ? (
            <Gap>{gapOf("total", total.delta, currencies[1])}</Gap>
          ) : (
            pair.status === "matched" && (
              <span className="inline-flex items-baseline gap-1.5">
                <Check aria-hidden size={15} strokeWidth={2} className="self-center" />
                Equal
              </span>
            )
          )
        }
      />
      {differences
        .filter((difference) => difference !== total)
        .map((difference) => {
          const [here, there] = saidBy(difference, currencies);
          return (
            <Line
              key={difference.field}
              label={labelFor(difference.field)}
              left={<Said parts={here} />}
              right={<Said parts={there} />}
              gap={
                difference.delta && (
                  <Gap>{gapOf(difference.field, difference.delta, currencies[1])}</Gap>
                )
              }
            />
          );
        })}
    </tbody>
  );
}

/** What an invoice comes to on one side, and where it is. */
function Side({
  invoice,
  total,
  severalFiles,
}: {
  invoice: ComparedInvoice | null;
  total: Parts | null;
  severalFiles: boolean;
}) {
  if (!invoice) return <NotThere />;
  const { total: sum, currency, filename } = invoice;
  return (
    <>
      {sum === null ? (
        <span className={cx(underAmount, "text-ink")}>No total</span>
      ) : (
        <span className="whitespace-nowrap text-print">
          <Marked parts={total ?? [written("total", sum, currency), "", ""]} />{" "}
          <span className="ml-0.5 inline-block w-7 text-left text-ink text-xs">{currency}</span>
        </span>
      )}
      <span className={cx(underAmount, "text-ink text-sm")}>
        {severalFiles && `${filename} `}
        {place(invoice)}
      </span>
    </>
  );
}

function Said({ parts }: { parts: Parts | null }) {
  if (!parts) return <NotThere />;
  return (
    <span className={cx(underAmount, "text-print")}>
      <Marked parts={parts} />
    </span>
  );
}

function NotThere() {
  return <span className={cx(underAmount, "font-medium text-wrong")}>Not there</span>;
}

export function PairBlanks({ report }: { report: Report }) {
  return (
    <>
      <Loading what="the invoices" />
      <div aria-hidden>
        <SideBySide
          label={LABEL}
          what="Invoice"
          left={sideName(report.left)}
          right={sideName(report.right)}
        >
          {["w-24", "w-20", "w-28"].map((width) => (
            <tbody key={width} className={together}>
              <Line
                label={
                  <>
                    <Blank className={cx("h-5", width)} />
                    <Blank className="mt-1 h-4 w-40 max-w-full" />
                  </>
                }
                left={<Blank className="mr-8.5 ml-auto h-5 w-20" />}
                right={<Blank className="mr-8.5 ml-auto h-5 w-20" />}
              />
            </tbody>
          ))}
        </SideBySide>
      </div>
    </>
  );
}
