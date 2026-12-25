"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeftRight, ClipboardCheck, Download, RotateCcw, Trash2 } from "lucide-react";
import type { Route } from "next";
import Link from "next/link";
import { useState } from "react";
import { Button, buttonClass } from "@/components/button";
import { Confirm } from "@/components/confirm";
import { FileIcon } from "@/components/file-icon";
import { PageMarks } from "@/components/page-marks";
import { ProblemNote } from "@/components/problem-note";
import { DOCUMENT_STATUS, Status } from "@/components/status";
import { isUnfinished } from "@/features/live/progress";
import { useRights } from "@/features/session/me";
import { isProblem } from "@/lib/api/client";
import { fewInvoicesQuery, fileAddress } from "@/lib/api/queries";
import type { DocumentDetail } from "@/lib/api/types";
import { count } from "@/lib/format";
import { aboutFile } from "./about-file";
import { useDocumentWork } from "./use-document-work";

export function DocumentHead({ document }: { document: DocumentDetail }) {
  const may = useRights();
  const unfinished = isUnfinished(document.status);
  // A file that failed as a whole has "Try again" beside the reason.
  const again = !unfinished && document.status !== "failed";
  return (
    <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-4">
      <div className="min-w-0">
        <h1 className="flex items-start gap-2 font-semibold text-2xl">
          <span className="grid h-8 shrink-0 place-items-center">
            <FileIcon kind={document.kind} size={22} />
          </span>
          <span className="min-w-0 break-words">{document.filename}</span>
        </h1>
        <p className="mt-1">{aboutFile(document)}</p>
        <div className="mt-2">
          {unfinished ? (
            <PageMarks document={document} />
          ) : (
            <Status look={DOCUMENT_STATUS[document.status]} />
          )}
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        {may.review && document.waiting > 0 && <ReviewLink document={document} />}
        {may.review && !unfinished && document.records > 0 && (
          <Link href={`/cross-check?check=${document.id}` as Route} className={buttonClass()}>
            <ArrowLeftRight aria-hidden size={17} strokeWidth={1.9} />
            Cross-check
          </Link>
        )}
        <a href={fileAddress(document.id)} download className={buttonClass()}>
          <Download aria-hidden size={17} strokeWidth={1.9} />
          Download
        </a>
        {may.review && again && <ReadAgain document={document} />}
        {may.remove && <Delete document={document} />}
      </div>
    </header>
  );
}

/** Leads to the first invoice in this file that waits. From there on one follows the other. */
function ReviewLink({ document }: { document: DocumentDetail }) {
  const first = useQuery(fewInvoicesQuery(document.id, { status: "needs_review" }, 1));
  const invoice = first.data?.items[0];
  if (!invoice) return null;
  return (
    <Link href={`/review/${invoice.id}` as Route} className={buttonClass({ look: "solid" })}>
      <ClipboardCheck aria-hidden size={17} strokeWidth={1.9} />
      Review {count(document.waiting, "invoice")}
    </Link>
  );
}

function ReadAgain({ document }: { document: DocumentDetail }) {
  const { again } = useDocumentWork(document);
  const [open, setOpen] = useState(false);
  /** What would be lost, in the words of the server. */
  const [loss, setLoss] = useState<string | null>(null);

  function start() {
    again.reset();
    setLoss(null);
    setOpen(true);
  }

  function confirm() {
    again.mutate(
      { scope: "all", discard_reviews: loss !== null },
      {
        onSuccess: () => setOpen(false),
        onError: (error) => {
          if (isProblem(error) && error.code === "reviewed_records") setLoss(error.message);
        },
      },
    );
  }

  return (
    <>
      <Button icon={RotateCcw} onClick={start}>
        Read again
      </Button>
      <Confirm
        open={open}
        onClose={() => setOpen(false)}
        onConfirm={confirm}
        title={loss ? "Discard what was done by hand?" : "Read this file again?"}
        action={loss ? "Discard and read again" : "Read again"}
        busy={again.isPending}
      >
        <p>
          {loss ??
            "It is read and checked from the start. The invoices found then take the place of the ones listed now."}
        </p>
        {again.error && !loss && <ProblemNote error={again.error} className="mt-3" />}
      </Confirm>
    </>
  );
}

function Delete({ document }: { document: DocumentDetail }) {
  const { remove } = useDocumentWork(document);
  const [open, setOpen] = useState(false);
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
        title={`Delete ${document.filename}?`}
        action="Delete this file"
        busy={remove.isPending}
      >
        <p>
          The file goes, and with it everything that was read from it, including corrections and
          decisions. This can’t be undone.
        </p>
        {remove.error && <ProblemNote error={remove.error} className="mt-3" />}
      </Confirm>
    </>
  );
}
