"use client";

import { ArrowRight, Check, CircleSlash, Undo2 } from "lucide-react";
import type { Route } from "next";
import Link from "next/link";
import { type RefObject, useRef } from "react";
import { Button, buttonClass } from "@/components/button";
import { Notice } from "@/components/notice";
import { ProblemNote } from "@/components/problem-note";
import type { InvoiceDetail } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { time } from "@/lib/format";
import type { Guard } from "@/lib/use-guard";
import { useKeptFocus } from "@/lib/use-kept-focus";
import { type Deed, hasErrors } from "./use-review";

/** What can be done with the invoice as a whole. Always in the same place, always in view. */
export function DecisionBar({
  invoice,
  changed,
  unsaved,
  mayReview,
  editable,
  busy,
  error,
  outdated,
  main,
  guard,
  nextId,
  onSave,
  onDecide,
  onDiscard,
  onGoOn,
}: {
  invoice: InvoiceDetail;
  changed: boolean;
  /** Something was typed that isn't saved, even if it can't be saved at the moment. */
  unsaved: boolean;
  mayReview: boolean;
  editable: boolean;
  busy: Deed | null;
  error: unknown;
  /** Somebody else has changed the invoice, and that has to be loaded first. */
  outdated: { load: () => void; isLoading: boolean } | null;
  /** The button that Enter leads to once everything is checked. */
  main: RefObject<HTMLButtonElement | null>;
  guard: Guard;
  nextId: string | null;
  onSave: (decision?: "approved") => void;
  onDecide: (decision: "approved" | "rejected" | "open") => void;
  onDiscard: () => void;
  /** The button that was pressed is gone, and the keyboard goes on from somewhere else. */
  onGoOn: () => void;
}) {
  const doubtful = hasErrors(invoice);
  const bar = useRef<HTMLElement>(null);
  const focus = useKeptFocus(busy !== null || Boolean(outdated?.isLoading), () => {
    if (main.current) onGoOn();
    else bar.current?.querySelector<HTMLElement>("button:enabled")?.focus();
  });

  return (
    <footer
      ref={bar}
      {...focus}
      onClickCapture={guard.sift}
      className="sticky bottom-14 z-20 border-rule-strong border-t bg-ground md:bottom-0"
    >
      {Boolean(error) && (
        <ProblemNote
          error={error}
          onRetry={outdated?.load}
          retry="Load their changes"
          busy={outdated?.isLoading}
          className="border-x-0 border-t-0"
        />
      )}
      {unsaved && !changed && (
        <Notice
          look="look"
          className="border-x-0 border-t-0"
          action={
            <Button size="small" onClick={onDiscard}>
              Discard it
            </Button>
          }
        >
          What you changed here isn’t saved.{" "}
          {isDecided(invoice)
            ? "Reopen the invoice to go on with it."
            : "You can go on with it once the file has been read."}
        </Notice>
      )}
      <div className="flex min-h-16 flex-wrap items-center justify-end gap-2 px-4 py-3">
        {nextId && (
          <Link
            href={`/review/${nextId}` as Route}
            prefetch
            className={cx(
              buttonClass({ look: "quiet" }),
              "-ml-2 mr-auto",
              changed && "max-sm:hidden",
            )}
          >
            {editable && invoice.review_status === "needs_review" ? "Skip" : "Next one waiting"}
            <ArrowRight aria-hidden size={16} strokeWidth={1.9} />
          </Link>
        )}
        {editable ? (
          <>
            {changed ? (
              <>
                <Button look="quiet" disabled={busy !== null} onClick={onDiscard}>
                  Discard
                </Button>
                <Button
                  busy={busy !== null && !busy.decision}
                  disabled={busy !== null}
                  onClick={() => onSave()}
                >
                  Save
                </Button>
              </>
            ) : (
              <Button
                icon={CircleSlash}
                busy={busy?.decision === "rejected"}
                disabled={busy !== null}
                onClick={() => onDecide("rejected")}
              >
                Set aside
              </Button>
            )}
            <Button
              ref={main}
              icon={Check}
              look={doubtful && !changed ? "plain" : "solid"}
              busy={busy?.decision === "approved"}
              disabled={busy !== null}
              onClick={() => (changed ? onSave("approved") : onDecide("approved"))}
            >
              {changed ? "Save and approve" : doubtful ? "Approve as it is" : "Approve"}
            </Button>
          </>
        ) : (
          <>
            <p className="min-w-0 flex-1 text-right">
              <Standing invoice={invoice} mayReview={mayReview} />
            </p>
            {mayReview && isDecided(invoice) && (
              <Button icon={Undo2} busy={busy !== null} onClick={() => onDecide("open")}>
                Reopen
              </Button>
            )}
          </>
        )}
      </div>
    </footer>
  );
}

export function isDecided({ review_status }: InvoiceDetail): boolean {
  return review_status === "approved" || review_status === "rejected";
}

/** Why nothing can be changed right now. */
function Standing({ invoice, mayReview }: { invoice: InvoiceDetail; mayReview: boolean }) {
  if (isDecided(invoice)) {
    const by = invoice.reviewed_by ? ` by ${invoice.reviewed_by}` : "";
    return (
      <span className="font-medium text-pen">
        {invoice.review_status === "approved" ? "Approved" : "Set aside"}
        {by}
        {invoice.reviewed_at && `, ${time(invoice.reviewed_at)}`}
      </span>
    );
  }
  return mayReview
    ? "The file is being read again. Its invoices can be changed once that is done."
    : "You can look at this invoice. Changing it takes a reviewer.";
}
