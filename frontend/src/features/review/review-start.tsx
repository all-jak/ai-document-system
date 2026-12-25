"use client";

import { useQuery } from "@tanstack/react-query";
import { ClipboardCheck } from "lucide-react";
import type { Route } from "next";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Loading } from "@/components/blank";
import { buttonClass } from "@/components/button";
import { Empty, Sheet } from "@/components/list";
import { ProblemNote } from "@/components/problem-note";
import { usePolling } from "@/features/live/live";
import { nextInvoiceQuery, statsQuery } from "@/lib/api/queries";
import { count } from "@/lib/format";

/** Opens the first invoice that is waiting, or says that there is none. */
export function ReviewStart() {
  const router = useRouter();
  const poll = usePolling(true);
  const next = useQuery({ ...nextInvoiceQuery(null), refetchInterval: poll });
  const stats = useQuery({ ...statsQuery, refetchInterval: poll });
  const id = next.data?.record_id ?? null;
  // What was first in line on the last visit has mostly been decided on since.
  const known = next.isFetchedAfterMount && next.isSuccess;
  const [wasEmpty, setWasEmpty] = useState(false);
  if (known && !id && !wasEmpty) setWasEmpty(true);

  useEffect(() => {
    if (known && id && !wasEmpty) router.replace(`/review/${id}` as Route);
  }, [known, id, wasEmpty, router]);

  if (next.isError && !wasEmpty) {
    return (
      <Page>
        <ProblemNote error={next.error} onRetry={() => void next.refetch()} />
      </Page>
    );
  }
  if (!wasEmpty) return <Loading what="the next invoice" />;

  const { queued = 0, processing = 0 } = stats.data?.documents ?? {};
  const unread = queued + processing;
  return (
    <Page>
      <Sheet>
        {id ? (
          <Empty
            title={`${count(next.data?.waiting ?? 1, "invoice")} came in to review`}
            action={
              <Link href={`/review/${id}` as Route} className={buttonClass({ look: "solid" })}>
                <ClipboardCheck aria-hidden size={17} strokeWidth={1.9} />
                Start
              </Link>
            }
          />
        ) : (
          <Empty
            title="Nothing is waiting for you"
            action={
              <Link href="/" className={buttonClass()}>
                Go to the inbox
              </Link>
            }
          >
            <p>
              Every invoice so far has passed its checks or was decided on. An invoice comes here
              when a value is missing or unclear, when a sum is off, or when it was seen before.
              {unread > 0 && ` ${count(unread, "file is", "files are")} still being read.`}
            </p>
          </Empty>
        )}
      </Sheet>
    </Page>
  );
}

function Page({ children }: { children: React.ReactNode }) {
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-5 px-4 py-6 sm:px-8">
      <h1 className="font-semibold text-2xl">Review</h1>
      {children}
    </div>
  );
}
