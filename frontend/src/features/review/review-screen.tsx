"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect } from "react";
import { Blank, Loading } from "@/components/blank";
import { buttonClass } from "@/components/button";
import { ProblemNote } from "@/components/problem-note";
import { isProblem } from "@/lib/api/client";
import { invoiceQuery } from "@/lib/api/queries";
import { Desk } from "./desk";
import { forget } from "./use-draft";

export function ReviewScreen({ id }: { id: string }) {
  const invoice = useQuery(invoiceQuery(id));
  const isGone = isProblem(invoice.error) && invoice.error.status === 404;

  // Its file was deleted or read again. Nobody can save anything on it any more.
  useEffect(() => {
    if (isGone) forget(id);
  }, [id, isGone]);

  if (invoice.data && !isGone) return <Desk key={id} invoice={invoice.data} />;
  if (invoice.isError) {
    return (
      <div className="mx-auto flex max-w-2xl flex-col items-start gap-4 px-4 py-10">
        <ProblemNote
          error={invoice.error}
          onRetry={() => void invoice.refetch()}
          className="w-full"
        />
        <Link href="/review" className={buttonClass()}>
          Go to the next invoice waiting
        </Link>
      </div>
    );
  }
  return <DeskOfBlanks />;
}

function DeskOfBlanks() {
  return (
    <div className="flex flex-col lg:grid lg:h-dvh lg:grid-cols-[minmax(0,55fr)_minmax(0,45fr)]">
      <Loading what="the invoice" />
      <div className="h-[42dvh] border-rule-strong border-b p-5 pt-17 lg:h-dvh lg:border-r lg:border-b-0">
        <Blank className="h-full bg-wash" />
      </div>
      <div className="flex flex-col gap-4 p-4">
        <Blank className="h-7 w-56" />
        <Blank className="h-5 w-40" />
        <Blank className="mt-3 h-40 bg-wash" />
        <Blank className="h-32 bg-wash" />
        <Blank className="h-60 bg-wash" />
      </div>
    </div>
  );
}
