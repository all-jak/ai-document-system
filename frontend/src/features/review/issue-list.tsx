"use client";

import { CircleAlert, ExternalLink, Highlighter, Info, PenLine } from "lucide-react";
import Link from "next/link";
import type { InvoiceDetail, Issue } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { type Draft, linesOf } from "./draft";
import { inkOf, isOutdated } from "./look";
import { boxNow } from "./next";

const MARKS = {
  wrong: { icon: CircleAlert, ink: "text-wrong" },
  look: { icon: Highlighter, ink: "text-print" },
  info: { icon: Info, ink: "text-ink" },
  touched: { icon: PenLine, ink: "text-pen" },
};

/** What is wrong or unclear, most serious first. Each entry leads to its box. */
export function IssueList({
  invoice,
  draft,
  onChoose,
}: {
  invoice: InvoiceDetail;
  draft: Draft;
  onChoose: (name: string) => void;
}) {
  if (!invoice.issues.length) return null;
  const lines = linesOf(invoice, draft);
  return (
    <ul className="border border-rule-strong bg-paper" aria-label="Problems">
      {invoice.issues.map((issue) => (
        <Entry
          key={issue.id}
          issue={issue}
          box={issue.field ? boxNow(lines, issue.field) : null}
          touched={isOutdated(invoice, draft, issue)}
          onChoose={onChoose}
        />
      ))}
    </ul>
  );
}

function Entry({
  issue,
  box,
  touched,
  onChoose,
}: {
  issue: Issue;
  /** What it is about, as long as that is there. */
  box: string | null;
  touched: boolean;
  onChoose: (name: string) => void;
}) {
  const { icon: Icon, ink } = MARKS[touched ? "touched" : inkOf(issue)];
  const text = (
    <>
      <Icon aria-hidden size={16} strokeWidth={2} className={cx("mt-0.5 shrink-0", ink)} />
      <span className={cx("min-w-0 flex-1", issue.severity === "info" && "text-ink-strong")}>
        <span className={issue.severity === "info" ? undefined : "text-print"}>
          {issue.message}
        </span>
        {touched && <span className="text-pen"> Changed, checked again when you save.</span>}
      </span>
    </>
  );
  return (
    <li className="flex items-start border-rule border-b last:border-b-0">
      {box ? (
        <button
          type="button"
          onClick={() => onChoose(box)}
          className="flex min-w-0 flex-1 items-start gap-2 px-3 py-2 text-left -outline-offset-2 hover:bg-wash"
        >
          {text}
        </button>
      ) : (
        <span className="flex min-w-0 flex-1 items-start gap-2 px-3 py-2">{text}</span>
      )}
      {issue.related && (
        <Link
          href={`/review/${issue.related.record_id}`}
          target="_blank"
          className="flex shrink-0 items-center gap-1 px-3 py-2 font-medium underline hover:no-underline"
        >
          Open the other one <ExternalLink aria-hidden size={14} />
          <span className="sr-only">in a new tab</span>
        </Link>
      )}
    </li>
  );
}
