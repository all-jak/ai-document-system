"use client";

import { useIsMutating } from "@tanstack/react-query";
import { type FormEvent, useRef, useState } from "react";
import { Button } from "@/components/button";
import { ProblemNote } from "@/components/problem-note";
import { Slip } from "@/components/slip";
import type { Document } from "@/lib/api/types";
import { FilePicker } from "./file-picker";
import { allFilesKey } from "./use-all-files";
import { useCompare } from "./use-compare";

const MISSING = {
  left: "Choose at least one file to check.",
  right: "Choose at least one file to compare with.",
};

/** The file that somebody came from, if any. */
export type Given = { file: Document | undefined; isComing: boolean };

/** The files on one side. At first that is the given one, unless another is chosen before it comes. */
function useSide({ file, isComing }: Given) {
  const [chosen, choose] = useState<Document[] | null>(null);
  return [chosen ?? (file ? [file] : []), choose, isComing && !chosen] as const;
}

/** A form that reads as a sentence: check these files against those. */
export function NewCheck({ first, second }: Record<"first" | "second", Given>) {
  const [left, setLeft, leftIsComing] = useSide(first);
  const [right, setRight, rightIsComing] = useSide(second);
  const [tried, setTried] = useState(false);
  const checkBox = useRef<HTMLInputElement>(null);
  const againstBox = useRef<HTMLInputElement>(null);

  const compare = useCompare();
  const isLooking = useIsMutating({ mutationKey: allFilesKey }) > 0;

  function submit(event: FormEvent) {
    event.preventDefault();
    setTried(true);
    if (!left.length) checkBox.current?.focus();
    else if (!right.length) againstBox.current?.focus();
    else compare.mutate({ left, right });
  }

  function change(set: (files: Document[]) => void) {
    return (files: Document[]) => {
      compare.reset();
      set(files);
    };
  }

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-3">
      <Slip className="md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]">
        <FilePicker
          label="Check"
          picked={left}
          onPicked={change(setLeft)}
          elsewhere={right}
          problem={tried && !left.length ? MISSING.left : null}
          input={checkBox}
        />
        <FilePicker
          label="Against"
          picked={right}
          onPicked={change(setRight)}
          elsewhere={left}
          problem={tried && !right.length ? MISSING.right : null}
          input={againstBox}
        />
        <Button
          type="submit"
          look="solid"
          // The answer leads to another page, which takes a moment as well.
          busy={compare.isPending || compare.isSuccess}
          disabled={isLooking || leftIsComing || rightIsComing}
          className="h-auto min-h-12 rounded-none px-8 text-md -outline-offset-4 focus-visible:outline-paper"
        >
          Compare
        </Button>
      </Slip>
      {compare.isError && <ProblemNote error={compare.error} />}
      <p className="max-w-prose">
        Invoices are paired by their number, or by supplier, date and total. Then every value that
        both sides have is compared.
      </p>
    </form>
  );
}
