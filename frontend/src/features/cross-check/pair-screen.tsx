"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ChevronLeft, ChevronRight } from "lucide-react";
import type { Route } from "next";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Blank, Loading } from "@/components/blank";
import { Button } from "@/components/button";
import { Hint } from "@/components/hint";
import { ProblemNote } from "@/components/problem-note";
import { useAreSingleKeysOn, useSingleKeys } from "@/features/shell/single-keys";
import { comparisonQuery, invoiceQuery, pairQuery } from "@/lib/api/queries";
import type { ComparisonDetail, PairInOrder, PairStatus } from "@/lib/api/types";
import { number } from "@/lib/format";
import { useQueryState } from "@/lib/use-query-state";
import { placesOf, rowsOf, sideName, statusIn, type Where } from "./compared";
import { Differences, Equal } from "./differences";
import { Missing, Original } from "./original";

/** One invoice as both sides have it: what differs, and below that the two originals. */
export function PairScreen({ id }: { id: string }) {
  const [params] = useQueryState();
  const at = Number(params.get("at")) || 1;
  const status = statusIn(params.get("show"));
  const report = useQuery(comparisonQuery(id));
  const found = useQuery(pairQuery(id, at, status));
  const error = report.error ?? found.error;

  if (report.data && found.data) {
    return <Both key={at} report={report.data} found={found.data} status={status} />;
  }
  return (
    <div className="flex flex-col gap-4 px-4 py-4">
      <BackLink id={id} status={status} />
      {error ? (
        <ProblemNote
          error={error}
          onRetry={() => void (report.error ? report : found).refetch()}
          className="max-w-2xl"
        />
      ) : (
        <>
          <Loading what="the two invoices" />
          <Blank className="h-7 w-56" />
          <div className="mt-4 grid gap-px lg:grid-cols-2">
            <Blank className="h-[60dvh] bg-wash" />
            <Blank className="h-[60dvh] bg-wash" />
          </div>
        </>
      )}
    </div>
  );
}

function Both({
  report,
  found,
  status,
}: {
  report: ComparisonDetail;
  found: PairInOrder;
  status: PairStatus | null;
}) {
  const { pair, previous, next } = found;
  const { left, right } = pair;
  const [, setParams] = useQueryState();
  const [chosen, setChosen] = useState<Where>(() => rowsOf(pair)[0] ?? { field: "total" });
  const ours = useQuery({ ...invoiceQuery(left?.record_id ?? ""), enabled: left !== null });
  const theirs = useQuery({ ...invoiceQuery(right?.record_id ?? ""), enabled: right !== null });
  const following = useQuery({
    ...pairQuery(report.id, next ?? 0, status),
    enabled: next !== null,
  });
  const ahead = following.data?.pair;

  const title = left?.invoice_number ?? right?.invoice_number ?? "Without a number";
  useEffect(() => {
    document.title = `${title} · AI Doc System`;
  }, [title]);

  const go = (to: number | null) => to !== null && setParams({ at: String(to) }, "replace");
  useSingleKeys({ j: () => go(next), k: () => go(previous) });

  /** Chosen anew every time, so that both files come back to it from wherever they are. */
  const choose = (where: Where) => setChosen({ ...where });
  const chooseMark = (side: 0 | 1) => (name: string) =>
    choose(pair.differences.find((one) => placesOf(one)[side] === name) ?? { field: name });
  const differing = (side: 0 | 1) =>
    pair.differences.map((one) => placesOf(one)[side]).filter((name) => name !== null);

  return (
    <div className="flex flex-col lg:h-dvh">
      <div className="grid border-rule-strong border-b xl:grid-cols-[minmax(0,1fr)_44rem_minmax(0,1fr)]">
        <header className="flex min-w-0 flex-wrap items-end justify-between gap-x-6 gap-y-2 px-4 py-3 xl:flex-col xl:items-start xl:justify-start">
          <div className="min-w-0">
            <BackLink id={report.id} status={status} />
            <h1 className="mt-1 break-words font-semibold text-xl">{title}</h1>
            <p className="break-words">{left?.supplier_name ?? right?.supplier_name}</p>
          </div>
          <Steps report={report} found={found} status={status} onGo={go} />
        </header>
        <Differences
          report={report}
          pair={pair}
          now={[ours.data, theirs.data]}
          chosen={chosen}
          onChoose={choose}
        />
        <Equal pair={pair} chosen={chosen} onChoose={choose} />
      </div>
      <div className="grid min-h-0 flex-1 lg:grid-cols-2 lg:grid-rows-[minmax(0,1fr)]">
        {left ? (
          <Original
            compared={left}
            invoice={ours}
            differing={differing(0)}
            chosen={chosen}
            active={placesOf(chosen)[0]}
            onActive={chooseMark(0)}
            ahead={ahead?.left ?? null}
          />
        ) : (
          <Missing name={sideName(report.left)} other={right} />
        )}
        {right ? (
          <Original
            compared={right}
            invoice={theirs}
            differing={differing(1)}
            chosen={chosen}
            active={placesOf(chosen)[1]}
            onActive={chooseMark(1)}
            ahead={ahead?.right ?? null}
          />
        ) : (
          <Missing name={sideName(report.right)} other={left} />
        )}
      </div>
    </div>
  );
}

function BackLink({ id, status }: { id: string; status: PairStatus | null }) {
  return (
    <Link
      href={`/cross-check/${id}?show=${status ?? "all"}` as Route}
      className="flex w-fit items-center gap-1.5 text-sm hover:underline"
    >
      <ArrowLeft aria-hidden size={15} strokeWidth={2} />
      Back to the report
    </Link>
  );
}

const KINDS: Record<PairStatus, string> = {
  mismatched: "different",
  left_only: "only on the left",
  right_only: "only on the right",
  matched: "equal",
};

/** Which one of the list this is, and the way to its neighbours. */
function Steps({
  report: { summary },
  found: { number: place, previous, next },
  status,
  onGo,
}: {
  report: ComparisonDetail;
  found: PairInOrder;
  status: PairStatus | null;
  onGo: (to: number | null) => void;
}) {
  const { matched, mismatched, left_only, right_only } = summary;
  const all = status ? summary[status] : matched + mismatched + left_only + right_only;
  const withKeys = useAreSingleKeysOn();
  return (
    <nav aria-label="Invoices in this list" className="flex items-center gap-1 xl:-ml-1.5">
      <Hint text={`Previous invoice${withKeys ? " (K)" : ""}`}>
        <Button
          look="quiet"
          size="small"
          icon={ChevronLeft}
          label="Previous invoice"
          disabled={previous === null}
          onClick={() => onGo(previous)}
        />
      </Hint>
      <span className="px-1 figures">
        {number(place)} of {number(all)}
        {status && ` ${KINDS[status]}`}
      </span>
      <Hint text={`Next invoice${withKeys ? " (J)" : ""}`}>
        <Button
          look="quiet"
          size="small"
          icon={ChevronRight}
          label="Next invoice"
          disabled={next === null}
          onClick={() => onGo(next)}
        />
      </Hint>
    </nav>
  );
}
