import type { ReactNode } from "react";
import { cx } from "@/lib/cx";
import { Button } from "./button";
import { ProblemNote } from "./problem-note";

/** The white field that lists sit in. */
export function Sheet({ className, children }: { className?: string; children: ReactNode }) {
  return <div className={cx("border border-rule-strong bg-paper", className)}>{children}</div>;
}

export function MoreButton({
  query,
  what,
}: {
  query: {
    hasNextPage: boolean;
    isFetchingNextPage: boolean;
    isFetchNextPageError: boolean;
    error: unknown;
    fetchNextPage: () => unknown;
  };
  what: string;
}) {
  if (!query.hasNextPage) return null;
  return (
    <div className="border-rule border-t">
      {query.isFetchNextPageError && (
        <ProblemNote error={query.error} className="border-x-0 border-t-0" />
      )}
      <div className="p-3 text-center">
        <Button busy={query.isFetchingNextPage} onClick={() => void query.fetchNextPage()}>
          Show more {what}
        </Button>
      </div>
    </div>
  );
}

/** For a list with nothing in it: why that is, and what to do about it. */
export function Empty({
  title,
  children,
  action,
}: {
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-start gap-3 px-6 py-10 sm:px-10">
      <h2 className="font-semibold text-lg">{title}</h2>
      {children && <div className="max-w-prose text-ink-strong">{children}</div>}
      {action}
    </div>
  );
}

export const th = "px-3 py-2 text-left font-normal text-ink text-xs whitespace-nowrap";
export const td = "px-3 py-2.5 align-middle";
