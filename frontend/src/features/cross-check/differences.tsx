import { Check } from "lucide-react";
import type { Route } from "next";
import Link from "next/link";
import { Hint } from "@/components/hint";
import type { ComparedInvoice, ComparisonDetail, InvoiceDetail, Pair } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { listing, place } from "@/lib/format";
import {
  changedTo,
  equalIn,
  type Files,
  gapOf,
  labelFor,
  type Parts,
  rowsOf,
  saidBy,
  sideName,
  type Where,
} from "./compared";
import { Gap, Marked } from "./side-by-side";

type Choosing = { chosen: Where; onChoose: (where: Where) => void };

const row = "max-md:grid max-md:grid-cols-2 max-md:gap-x-8 max-md:px-4 max-md:py-1.5";
const cell = "px-4 py-1.5 align-baseline max-md:p-0";
const head = "px-4 pt-3 pb-2 align-bottom font-normal md:w-48 max-md:p-0";

/**
 * The values of both sides, meeting at the line that also divides the two files below. Choosing
 * one lights up its place in both.
 */
export function Differences({
  report,
  pair,
  now,
  chosen,
  onChoose,
}: Choosing & {
  report: Pick<ComparisonDetail, "left" | "right">;
  pair: Pair;
  /** Both invoices as they are today. */
  now: readonly [InvoiceDetail | undefined, InvoiceDetail | undefined];
}) {
  const { left, right, status } = pair;
  const currencies = [left?.currency ?? null, right?.currency ?? null] as const;
  return (
    <div className="relative min-w-0 border-rule-strong bg-paper max-xl:border-t xl:border-x">
      <div className="mx-auto max-h-[36dvh] max-w-176 scroll-pt-18 overflow-y-auto">
        <table aria-label="What differs" className="w-full table-fixed max-md:block">
          <thead className="sticky top-0 z-10 bg-paper max-md:block">
            <tr className={row}>
              <td className="max-md:hidden md:w-40" />
              <th scope="col" className={cx(head, "text-right")}>
                <SideHead invoice={left} files={report.left} />
              </th>
              <th scope="col" className={cx(head, "text-left")}>
                <SideHead invoice={right} files={report.right} />
              </th>
              <td className="max-md:hidden" />
            </tr>
          </thead>
          <tbody className="max-md:block">
            {rowsOf(pair).map((difference) => {
              const { field, delta } = difference;
              const lit = field === chosen.field;
              const [here, there] = saidBy(difference, currencies);
              const figure = delta !== null || field === "total";
              return (
                <tr
                  key={field}
                  onClick={() => onChoose(difference)}
                  className={cx(row, "cursor-pointer", lit ? "bg-rail" : "hover:bg-wash")}
                >
                  <th scope="row" className={cx(cell, "pr-0 text-left font-normal")}>
                    {/* The row notices that this was pressed. */}
                    <button type="button" aria-pressed={lit} className="text-left">
                      {labelFor(field)}
                    </button>
                  </th>
                  <td className={cx(cell, "break-words text-right max-md:row-start-2")}>
                    <Value
                      invoice={left}
                      parts={here}
                      figure={figure}
                      now={changedTo(now[0], field, difference.left)}
                    />
                  </td>
                  <td className={cx(cell, "break-words max-md:row-start-2")}>
                    <Value
                      invoice={right}
                      parts={there}
                      figure={figure}
                      now={changedTo(now[1], field, difference.right)}
                    />
                  </td>
                  <td
                    className={cx(cell, "text-right max-md:col-start-2 max-md:row-start-1 md:pl-0")}
                  >
                    {delta ? (
                      <Gap>{gapOf(field, delta, currencies[1])}</Gap>
                    ) : (
                      status === "matched" && (
                        <span className="inline-flex items-baseline gap-1.5">
                          <Check aria-hidden size={15} strokeWidth={2} className="self-center" />
                          Equal
                        </span>
                      )
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <span
        aria-hidden
        className="pointer-events-none absolute inset-y-0 left-1/2 z-20 w-px bg-rule-strong max-lg:hidden"
      />
    </div>
  );
}

function SideHead({ invoice, files }: { invoice: ComparedInvoice | null; files: Files }) {
  if (!invoice) return <span className="break-words text-ink">{sideName(files)}</span>;
  return (
    <>
      <Hint text="Open this invoice">
        <Link
          href={`/review/${invoice.record_id}` as Route}
          prefetch={false}
          className="break-words font-medium underline decoration-rule-strong hover:decoration-current"
        >
          {invoice.filename}
        </Link>
      </Hint>
      <span className="block break-words text-ink text-sm">{place(invoice)}</span>
    </>
  );
}

function Value({
  invoice,
  parts,
  figure,
  now,
}: {
  invoice: ComparedInvoice | null;
  parts: Parts | null;
  /** Figures end at the same line, also where they don't end at the edge of their column. */
  figure: boolean;
  now: string | null;
}) {
  if (!invoice || !parts) {
    const figureMissing = invoice && figure;
    return (
      <span className={figureMissing ? "text-ink" : "font-medium text-wrong"}>
        {figureMissing ? "No total" : "Not there"}
      </span>
    );
  }
  return (
    <span className={cx("text-print", figure && "inline-block min-w-24 text-right figures")}>
      <Marked parts={parts} />
      {now && <span className="block font-medium text-pen">now {now}</span>}
    </span>
  );
}

/** What was found to be the same. Its place can be looked at just as well. */
export function Equal({ pair, chosen, onChoose }: Choosing & { pair: Pair }) {
  const rows = rowsOf(pair).map(({ field }) => field);
  const { fields, lines } = equalIn(pair);
  const others = fields.filter((name) => !rows.includes(name));
  const missing = pair.not_compared.map((name) => labelFor(name).toLowerCase());
  if (!others.length && !lines && !missing.length) return null;
  return (
    <div className="flex min-w-0 flex-col gap-2 px-4 py-3">
      {(others.length > 0 || lines) && (
        <fieldset className="-mx-2 flex min-w-0 flex-wrap gap-y-0.5">
          <legend className="mb-1 px-2 text-ink text-xs">Equal</legend>
          {others.map((name) => {
            const lit = name === chosen.field;
            return (
              <button
                key={name}
                type="button"
                aria-pressed={lit}
                onClick={() => onChoose({ field: name })}
                className={cx(
                  equal,
                  "transition-colors duration-150",
                  lit ? "bg-rail" : "hover:bg-rail/60",
                )}
              >
                <Check aria-hidden size={14} strokeWidth={2} />
                {labelFor(name)}
              </button>
            );
          })}
          {lines && (
            <span className={equal}>
              <Check aria-hidden size={14} strokeWidth={2} />
              Line items
            </span>
          )}
        </fieldset>
      )}
      {missing.length > 0 && <p className="text-sm">Not on both sides: {listing(missing)}</p>}
    </div>
  );
}

const equal = "inline-flex h-7 items-center gap-1 rounded-box px-2";
