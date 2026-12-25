"use client";

import { useQuery } from "@tanstack/react-query";
import { Blank, Loading } from "@/components/blank";
import { Sheet } from "@/components/list";
import { ProblemNote } from "@/components/problem-note";
import { isUnfinished } from "@/features/live/progress";
import { documentHistoryQuery } from "@/lib/api/queries";
import type { DocumentDetail, HistoryEvent } from "@/lib/api/types";
import { exactTime } from "@/lib/format";
import { READING_MS } from "./reading";
import { SeverityIcon } from "./severity-icon";

/** Everything that happened to a file, from its upload on. */
export function HistoryTab({ document }: { document: DocumentDetail }) {
  const history = useQuery({
    ...documentHistoryQuery(document.id),
    refetchInterval: isUnfinished(document.status) ? READING_MS : false,
  });
  if (history.isError && !history.data) {
    return <ProblemNote error={history.error} onRetry={() => void history.refetch()} />;
  }
  return (
    <Sheet>
      {history.data ? (
        <ol>
          {history.data.map((event) => (
            <Entry key={event.id} event={event} />
          ))}
        </ol>
      ) : (
        <div className="flex flex-col gap-3 p-4">
          <Loading what="the history" />
          {["w-64", "w-80", "w-72", "w-96"].map((width) => (
            <Blank key={width} className={`h-5 max-w-full ${width}`} />
          ))}
        </div>
      )}
    </Sheet>
  );
}

function Entry({ event }: { event: HistoryEvent }) {
  return (
    <li className="grid gap-x-6 border-rule border-b px-4 py-2 last:border-b-0 sm:grid-cols-[12rem_minmax(0,1fr)_auto]">
      <time dateTime={event.created_at} className="whitespace-nowrap figures">
        {exactTime(event.created_at)}
      </time>
      <span className="flex min-w-0 items-start gap-2 text-print">
        {event.level !== "info" && <SeverityIcon severity={event.level} />}
        <span className="min-w-0 break-words">{event.message}</span>
      </span>
      {event.user && <span className="font-medium text-pen">{event.user}</span>}
    </li>
  );
}
