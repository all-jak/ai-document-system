"use client";

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { CircleX, RotateCw } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Blank, Loading } from "@/components/blank";
import { Button } from "@/components/button";
import { FilterTabs } from "@/components/filter-tabs";
import { Empty, MoreButton, Sheet } from "@/components/list";
import { Notice } from "@/components/notice";
import { ProblemNote } from "@/components/problem-note";
import { READING_MS } from "@/features/documents/reading";
import { usePolling } from "@/features/live/live";
import { useRights } from "@/features/session/me";
import { jobsQuery, statsQuery } from "@/lib/api/queries";
import type { Job, Stats } from "@/lib/api/types";
import { duration, exactTime, number } from "@/lib/format";
import { useQueryState } from "@/lib/use-query-state";
import { StepBlanks, type StepRow, StepTable } from "./step-table";
import { byFile, idleFor, lastDay, stepName } from "./steps";
import { useTryAgain } from "./use-try-again";

type Steps = Stats["steps"];
type View = "failed" | "running" | "waiting";

const STATUS = { failed: "failed", running: "running", waiting: "queued" } as const;
const EMPTY: Record<View, { title: string; text: string }> = {
  failed: {
    title: "Nothing has failed",
    text: "Files that couldn’t be processed, or only in part, are listed here and can be tried again.",
  },
  running: {
    title: "Nothing is being worked on",
    text: "A file is read as soon as it was uploaded. Every step of that shows up here.",
  },
  waiting: {
    title: "Nothing is waiting",
    text: "When more is uploaded than can be read at once, what comes next waits here.",
  },
};

function isBusy(steps: Steps | undefined): boolean {
  return !!steps && steps.running + steps.waiting > 0;
}

/** How processing goes: what has failed, what is being done, and what comes next. */
export function ActivityScreen() {
  const polling = usePolling(true);
  const stats = useQuery({
    ...statsQuery,
    refetchInterval: ({ state }) => (isBusy(state.data?.steps) ? READING_MS : polling),
  });
  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5 px-4 py-6 sm:px-8">
      <header>
        <h1 className="font-semibold text-2xl">Activity</h1>
        {stats.data && <p className="mt-1 text-pretty">{lastDay(stats.data.last_day)}</p>}
        {stats.isPending && <Blank className="mt-1 h-5 w-120 max-w-full" />}
      </header>
      {stats.data ? (
        <Work steps={stats.data.steps} />
      ) : stats.isError ? (
        <ProblemNote error={stats.error} onRetry={() => void stats.refetch()} />
      ) : (
        <>
          <Loading what="the activity" />
          <Blank className="h-48 bg-wash" />
        </>
      )}
    </div>
  );
}

function Work({ steps }: { steps: Steps }) {
  const [params, setParams] = useQueryState();
  const [first] = useState(() => mostUrgent(steps));
  const wanted = params.get("show") ?? "";
  const view = wanted in STATUS ? (wanted as View) : first;
  const counts = {
    failed: steps.files_with_failures,
    running: steps.running,
    waiting: steps.waiting,
  };
  const expected = counts[view];
  const jobs = useInfiniteQuery({
    ...jobsQuery(STATUS[view]),
    refetchInterval: ({ state }) =>
      isBusy(steps) || (expected > 0 && !state.data?.pages[0]?.items.length) ? READING_MS : false,
  });
  const { review: may } = useRights();
  const { one, all } = useTryAgain();
  const idle = idleFor(steps);

  // The numbers are newer than the list, or the other way round. Neither is a reason to
  // say that nothing is there.
  const items = expected ? (jobs.data?.pages.flatMap((page) => page.items) ?? []) : [];
  const rows = view === "failed" ? failedRows() : items.map((job) => stepRow(job, view));

  function failedRows(): StepRow[] {
    return byFile(items).map((file) => ({
      key: file.id,
      document: file,
      what: file.problems.map(({ step, message, tries }) => (
        <What key={`${step} ${message}`} step={step} failed>
          {message}
          {tries > 1 && <span className="text-ink-strong"> Tried {number(tries)} times.</span>}
        </What>
      )),
      at: file.at,
      action: may && (
        <Button
          size="small"
          icon={RotateCw}
          busy={one.isPending && one.variables.id === file.id}
          onClick={() => one.mutate(file)}
        >
          Try again<span className="sr-only">: {file.filename}</span>
        </Button>
      ),
    }));
  }

  return (
    <>
      {idle !== null && (
        <Notice look="look">
          Work has waited for {duration(Math.round(idle))} and nobody is doing it. The workers may
          have stopped.
        </Notice>
      )}
      <section aria-label="Steps" className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
          <FilterTabs
            label="Show"
            options={[
              { value: "failed", text: "Failed", count: counts.failed },
              { value: "running", text: "Running", count: counts.running },
              { value: "waiting", text: "Waiting", count: counts.waiting },
            ]}
            value={view}
            onChange={(next) => setParams({ show: next })}
          />
          {may && view === "failed" && counts.failed > 1 && (
            <Button icon={RotateCw} busy={all.isPending} onClick={() => all.mutate()}>
              Try all again
            </Button>
          )}
        </div>
        {jobs.isError && !jobs.data ? (
          <ProblemNote error={jobs.error} onRetry={() => void jobs.refetch()} />
        ) : (
          <Sheet>
            {rows.length ? (
              <StepTable {...COLUMNS[view]} rows={rows} />
            ) : expected ? (
              <StepBlanks />
            ) : (
              <Empty title={EMPTY[view].title}>{EMPTY[view].text}</Empty>
            )}
            {rows.length > 0 && (
              <MoreButton query={jobs} what={view === "failed" ? "files" : "steps"} />
            )}
          </Sheet>
        )}
      </section>
    </>
  );
}

const COLUMNS: Record<View, { label: string; what: string; when: string }> = {
  failed: { label: "Files with failed steps", what: "What failed", when: "When" },
  running: { label: "Running steps", what: "Step", when: "Started" },
  waiting: { label: "Waiting steps", what: "Step", when: "Waiting since" },
};

function mostUrgent({ failed, running, waiting }: Steps): View {
  if (failed) return "failed";
  return waiting && !running ? "waiting" : running ? "running" : "failed";
}

function stepRow(job: Job, view: View): StepRow {
  const { id, document_id, filename, document_kind: kind, error_message: message } = job;
  const postponed = view === "waiting" && job.attempt > 0;
  return {
    key: id,
    document: { id: document_id, filename, kind },
    what: (
      <What step={stepName(job)}>
        {postponed && (
          <>
            {message}
            <span className="text-ink-strong"> Next try: {exactTime(job.available_at)}</span>
          </>
        )}
      </What>
    ),
    at: view === "running" ? job.started_at : job.created_at,
  };
}

/** A step, and what there is to say about it. */
function What({
  step,
  failed = false,
  children,
}: {
  step: string;
  failed?: boolean;
  children?: ReactNode;
}) {
  return (
    <div className="flex items-start gap-1.5 not-first:mt-2">
      {failed && (
        <CircleX aria-hidden size={15} strokeWidth={2} className="mt-0.75 shrink-0 text-wrong" />
      )}
      <div className="min-w-0">
        <p className={children ? undefined : "text-print"}>{step}</p>
        {children && <p className="max-w-prose text-print">{children}</p>}
      </div>
    </div>
  );
}
