"use client";

import { ArrowLeftRight, CircleSlash, RotateCw, Undo2 } from "lucide-react";
import type { Route } from "next";
import Link from "next/link";
import { type ReactNode, useId, useRef } from "react";
import { Button, buttonClass } from "@/components/button";
import { messageOf } from "@/components/problem-note";
import { warn } from "@/components/toast";
import { isUnfinished } from "@/features/live/progress";
import { useRights } from "@/features/session/me";
import type { DocumentDetail, Issue } from "@/lib/api/types";
import { count, number } from "@/lib/format";
import { INSIDE } from "@/lib/kind";
import { useGuard } from "@/lib/use-guard";
import { useKeptFocus } from "@/lib/use-kept-focus";
import { SeverityIcon } from "./severity-icon";
import { useDocumentWork } from "./use-document-work";

/** Nothing is wrong with a page that was hard to read, but it is worth a look. */
const signOf = ({ code, severity }: Issue) => (code === "poor_scan" ? "warning" : severity);

/** What is wrong with the file as a whole, and what can be done about it. */
export function Problems({
  document,
  onPages,
}: {
  document: DocumentDetail;
  /** Shows the pages, from this one on. */
  onPages: (first: number) => void;
}) {
  const { review: may } = useRights();
  const { again, accept, typeIn, decideCopies } = useDocumentWork(document);
  const finished = !isUnfinished(document.status);
  const editable = may && finished;
  const failed = document.status === "failed";
  const open = failed ? [] : document.issues.filter((issue) => !issue.dismissed);
  /** A single copy says so itself. */
  const waiting = finished && document.copies.waiting > 1 ? document.copies.waiting : 0;
  const aside = finished && document.copies.set_aside > 1 ? document.copies.set_aside : 0;

  const list = useRef<HTMLUListElement>(null);
  const row = useRef(0);
  const guard = useGuard([failed, waiting, aside, ...open.map(({ id }) => id)].join(" "));
  const focus = useKeptFocus(
    accept.isPending || decideCopies.isPending || again.isPending || typeIn.isPending,
    () => {
      const rows = [...(list.current?.children ?? [])];
      rows[Math.min(row.current, rows.length - 1)]?.querySelector("button")?.focus();
    },
  );

  const tryAgain = (
    <Button
      size="small"
      icon={RotateCw}
      busy={again.isPending}
      onClick={() =>
        again.mutate(
          { scope: "failed", discard_reviews: false },
          { onError: (error) => warn(messageOf(error)) },
        )
      }
    >
      Try again
    </Button>
  );

  function helpWith({ code, actual }: Issue): ReactNode {
    switch (code) {
      case "no_invoice_found":
        return document.page_count === 1 || document.kind === "csv" ? (
          <Button size="small" busy={typeIn.isPending} onClick={() => typeIn.mutate(1)}>
            Type one in
          </Button>
        ) : (
          <Button size="small" onClick={() => onPages(1)}>
            Look at the {INSIDE[document.kind].toLowerCase()}
          </Button>
        );
      case "illegible_pages": {
        // They would be read in the same way again. The numbers are given in words: 2, 5–7 and 9.
        const first = Number.parseInt(actual ?? "", 10) || 1;
        return (
          <Button size="small" onClick={() => onPages(first)}>
            Look at the {actual === `${first}` ? "page" : "pages"}
          </Button>
        );
      }
      case "read_later":
        // Everything was read by now, only later than somebody worked on it.
        return null;
      default:
        return tryAgain;
    }
  }

  function wayOut(issue: Issue): ReactNode {
    if (!editable || issue.severity === "info") return null;
    return (
      <>
        {helpWith(issue)}
        <Button
          size="small"
          busy={accept.isPending && accept.variables === issue.id}
          onClick={() => accept.mutate(issue.id)}
        >
          Accept
        </Button>
      </>
    );
  }

  if (!failed && !open.length && !waiting && !aside) return null;
  const { document_id: original, filename } = document.copies;
  const compareBoth = original && (
    <Link
      href={`/cross-check?check=${original}&against=${document.id}` as Route}
      className={buttonClass({ size: "small" })}
    >
      <ArrowLeftRight aria-hidden size={15} strokeWidth={1.9} />
      Cross-check both
    </Link>
  );
  return (
    <ul
      ref={list}
      aria-label="Problems with this file"
      onFocus={(event) => {
        focus.onFocus(event);
        const rows = [...event.currentTarget.children];
        row.current = rows.findIndex((one) => one.contains(event.target));
      }}
      onBlur={focus.onBlur}
      onClickCapture={guard.sift}
      className="border border-rule-strong bg-paper"
    >
      {failed && (
        <Problem
          severity="error"
          message={document.error_message ?? "This file couldn’t be read."}
          actions={editable && tryAgain}
        />
      )}
      {open.map((issue) => (
        <Problem
          key={issue.id}
          severity={signOf(issue)}
          message={issue.message}
          actions={wayOut(issue)}
        />
      ))}
      {waiting > 0 && (
        <Problem
          severity="warning"
          message={`${ofAll(waiting, document.records)} already received in ${filename ?? "other files"}.`}
          actions={
            editable && (
              <>
                {compareBoth}
                <Button
                  size="small"
                  icon={CircleSlash}
                  busy={decideCopies.isPending}
                  onClick={() => decideCopies.mutate("rejected")}
                >
                  Set aside {all(waiting)}
                </Button>
              </>
            )
          }
        />
      )}
      {aside > 0 && (
        <Problem
          severity="info"
          message={`${count(aside, "invoice")} are set aside, as copies of those in ${filename ?? "other files"}. A cross-check still compares them.`}
          actions={
            editable && (
              <>
                {!waiting && compareBoth}
                <Button
                  size="small"
                  icon={Undo2}
                  busy={decideCopies.isPending}
                  onClick={() => decideCopies.mutate("open")}
                >
                  Reopen {all(aside)}
                </Button>
              </>
            )
          }
        />
      )}
    </ul>
  );
}

const all = (many: number) => (many === 2 ? "both" : `all ${number(many)}`);

function ofAll(many: number, invoices: number): string {
  if (many < invoices) return `${number(many)} of these invoices were`;
  return many === 2 ? "Both invoices were" : `All ${number(many)} invoices were`;
}

function Problem({
  severity,
  message,
  actions,
}: {
  severity: Issue["severity"];
  message: string;
  actions: ReactNode;
}) {
  const id = useId();
  return (
    <li className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-rule border-b px-4 py-2.5 last:border-b-0">
      <span className="flex min-w-0 flex-1 basis-80 items-start gap-2.5">
        <SeverityIcon severity={severity} />
        <span id={id} className="min-w-0 max-w-prose text-print">
          {message}
        </span>
      </span>
      {actions && (
        <fieldset aria-labelledby={id} className="flex flex-wrap gap-2">
          {actions}
        </fieldset>
      )}
    </li>
  );
}
