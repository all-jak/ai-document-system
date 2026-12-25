"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, RotateCw, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Blank, Loading } from "@/components/blank";
import { Button, buttonClass } from "@/components/button";
import { Confirm } from "@/components/confirm";
import { FilterTabs } from "@/components/filter-tabs";
import { MoreButton, Sheet } from "@/components/list";
import { Notice } from "@/components/notice";
import { ProblemNote } from "@/components/problem-note";
import { tell } from "@/components/toast";
import { useRights } from "@/features/session/me";
import { api, call, isProblem } from "@/lib/api/client";
import { comparisonQuery, comparisonsKey, pairsQuery } from "@/lib/api/queries";
import type { ComparisonDetail } from "@/lib/api/types";
import { ago, count, number, time } from "@/lib/format";
import { useQueryState } from "@/lib/use-query-state";
import {
  agreement,
  type Files,
  gapOf,
  type Shown,
  shownIn,
  sideName,
  totalsOf,
  verdict,
  written,
} from "./compared";
import { PairBlanks, PairTable } from "./pair-table";
import { Gap, Line, SideBySide, underAmount } from "./side-by-side";
import { useCompare } from "./use-compare";

/** What came out when two sets of files were compared. */
export function ReportScreen({ id }: { id: string }) {
  const report = useQuery(comparisonQuery(id));
  const gone = isProblem(report.error) && report.error.status === 404;
  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5 px-4 py-6 sm:px-8">
      {report.data && !gone ? (
        <Report report={report.data} />
      ) : report.isError ? (
        <div className="flex flex-col items-start gap-4">
          <ProblemNote
            error={report.error}
            onRetry={gone ? undefined : () => void report.refetch()}
            className="w-full"
          />
          <Link href="/cross-check" className={buttonClass()}>
            Go to all cross-checks
          </Link>
        </div>
      ) : (
        <>
          <Loading what="the cross-check" />
          <Blank className="h-8 w-96 max-w-full" />
          <Blank className="h-5 w-72 max-w-full" />
          <Blank className="mt-6 h-72 bg-wash" />
        </>
      )}
    </div>
  );
}

function Report({ report }: { report: ComparisonDetail }) {
  const { summary, left, right } = report;
  const [params, setParams] = useQueryState();
  const show = shownIn(params.get("show"), summary);
  const pairs = useInfiniteQuery(pairsQuery(report.id, show === "all" ? null : show));

  useEffect(() => {
    document.title = `${report.name} · AI Doc System`;
  }, [report.name]);

  const kinds: { value: Shown; text: string; count: number }[] = [
    { value: "mismatched", text: "Different", count: summary.mismatched },
    { value: "left_only", text: `Only in ${sideName(left)}`, count: summary.left_only },
    { value: "right_only", text: `Only in ${sideName(right)}`, count: summary.right_only },
    { value: "matched", text: "Equal", count: summary.matched },
  ];
  const there = kinds.filter((kind) => kind.count > 0);
  const all = there.reduce((sum, kind) => sum + kind.count, 0);

  return (
    <>
      <Head report={report} />
      {report.outdated && <Outdated report={report} />}
      <p className="font-medium text-lg">{verdict(summary)}</p>
      <Totals report={report} />
      <div className="mt-2 flex flex-col gap-3">
        {there.length > 1 && (
          <FilterTabs
            label="Show"
            options={[...there, { value: "all", text: "All", count: all }]}
            value={show}
            onChange={(next) => setParams({ show: next })}
          />
        )}
        {pairs.isError && !pairs.data ? (
          <ProblemNote error={pairs.error} onRetry={() => void pairs.refetch()} />
        ) : (
          <Sheet>
            {pairs.data ? (
              <PairTable
                report={report}
                pairs={pairs.data.pages.flatMap((page) => page.pairs)}
                show={show}
                faded={pairs.isPlaceholderData}
              />
            ) : (
              <PairBlanks report={report} />
            )}
            <MoreButton query={pairs} what="invoices" />
          </Sheet>
        )}
      </div>
    </>
  );
}

function Head({ report }: { report: ComparisonDetail }) {
  const { review: may } = useRights();
  const { id, name, left, right, created_at: at } = report;
  return (
    <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-4">
      <div className="min-w-0">
        <h1 className="break-words font-semibold text-2xl">{name}</h1>
        <p className="mt-1">
          Compared{" "}
          <time dateTime={at} title={time(at)}>
            {ago(at)}
          </time>
          . {count(invoicesIn(left), "invoice")} against {number(invoicesIn(right))}.
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        <a href={`/api/v1/comparisons/${id}/export.csv`} download className={buttonClass()}>
          <Download aria-hidden size={17} strokeWidth={1.9} />
          Download as CSV
        </a>
        {may && <Delete report={report} />}
      </div>
    </header>
  );
}

function invoicesIn(files: Files): number {
  return files.reduce((sum, { invoices }) => sum + invoices, 0);
}

function Delete({ report: { id, name } }: { report: ComparisonDetail }) {
  const client = useQueryClient();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const remove = useMutation({
    mutationFn: () =>
      call(
        api.DELETE("/v1/comparisons/{comparison_id}", { params: { path: { comparison_id: id } } }),
      ),
    onSuccess: () => {
      // Whoever comes back to this address gets to know that the report is gone.
      void client.invalidateQueries({ queryKey: comparisonsKey, refetchType: "none" });
      tell(`Deleted: ${name}`);
      router.push("/cross-check");
    },
  });
  return (
    <>
      <Button
        icon={Trash2}
        onClick={() => {
          remove.reset();
          setOpen(true);
        }}
      >
        Delete
      </Button>
      <Confirm
        open={open}
        onClose={() => setOpen(false)}
        onConfirm={() => remove.mutate()}
        title="Delete this cross-check?"
        action="Delete this cross-check"
        busy={remove.isPending || remove.isSuccess}
      >
        <p>Only this report goes. The files and their invoices stay as they are.</p>
        {remove.error && <ProblemNote error={remove.error} className="mt-3" />}
      </Confirm>
    </>
  );
}

/** A report shows the files as they were. What was corrected since is not in it. */
function Outdated({ report }: { report: ComparisonDetail }) {
  const { review: may } = useRights();
  const compare = useCompare();
  return (
    <>
      <Notice
        look="look"
        action={
          may && (
            <Button
              size="small"
              icon={RotateCw}
              busy={compare.isPending || compare.isSuccess}
              onClick={() => compare.mutate(report)}
            >
              Compare again
            </Button>
          )
        }
      >
        Something in these files has changed since. This is how they were.
      </Notice>
      {compare.isError && <ProblemNote error={compare.error} />}
    </>
  );
}

/** What both sides add up to, as far as that isn't the same. */
function Totals({ report: { summary, left, right } }: { report: ComparisonDetail }) {
  const totals = totalsOf(summary);
  const different = totals.filter(({ delta }) => delta !== "0");
  const equal = agreement(totals);
  return (
    <div className="flex flex-col gap-2">
      {different.length > 0 && (
        <Sheet>
          <SideBySide label="Totals" what="Total in" left={sideName(left)} right={sideName(right)}>
            <tbody className="max-md:block max-md:py-1 md:[&>:first-child>*]:pt-2 md:[&>:last-child>*]:pb-2">
              {different.map(({ currency, left: ours, right: theirs, delta }) => (
                <Line
                  key={currency}
                  label={currency ?? "No currency"}
                  left={<Sum value={ours} currency={currency} />}
                  right={<Sum value={theirs} currency={currency} />}
                  gap={<Gap>{gapOf("total", delta, currency)}</Gap>}
                />
              ))}
            </tbody>
          </SideBySide>
        </Sheet>
      )}
      {equal && <p>{equal}</p>}
    </div>
  );
}

function Sum({ value, currency }: { value: string | null; currency: string | null }) {
  return (
    <span className={underAmount}>
      {value === null ? "None" : written("total", value, currency)}
    </span>
  );
}
