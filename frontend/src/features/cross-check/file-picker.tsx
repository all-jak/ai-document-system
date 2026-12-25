"use client";

import { Combobox } from "@base-ui/react/combobox";
import { useInfiniteQuery } from "@tanstack/react-query";
import { Check, X } from "lucide-react";
import { type Ref, useId, useState } from "react";
import { FileIcon } from "@/components/file-icon";
import { messageOf } from "@/components/problem-note";
import { SlipBox, slipInput } from "@/components/slip";
import { DOCUMENT_STATUS } from "@/components/status";
import { isUnfinished } from "@/features/live/progress";
import { documentsQuery } from "@/lib/api/queries";
import type { Document } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { ago, count } from "@/lib/format";
import { useDebounced } from "@/lib/use-debounced";

/** One side of a cross-check: any number of files, found by a part of their name. */
export function FilePicker({
  label,
  picked,
  onPicked,
  elsewhere,
  problem,
  input,
}: {
  label: string;
  picked: Document[];
  onPicked: (files: Document[]) => void;
  /** What is on the other side already. Nothing is compared with itself. */
  elsewhere: readonly Document[];
  problem: string | null;
  input?: Ref<HTMLInputElement>;
}) {
  const id = useId();
  const [typed, setTyped] = useState("");
  const filename = useDebounced(typed.trim(), 200);
  const files = useInfiniteQuery(documentsQuery(filename ? { filename } : {}));
  const found = files.data?.pages[0]?.items ?? [];

  return (
    <div className="flex min-w-0 flex-col bg-paper">
      <Combobox.Root
        multiple
        items={found}
        filter={null}
        value={picked}
        onValueChange={(next, { reason }) => {
          // Pressed while the list is closed, this key would take out every file at once.
          if (reason === "escape-key") return;
          onPicked(next);
          setTyped("");
        }}
        inputValue={typed}
        onInputValueChange={setTyped}
        itemToStringLabel={(file: Document) => file.filename}
        isItemEqualToValue={(one, other) => one.id === other.id}
        autoHighlight
      >
        <Combobox.InputGroup
          render={(props) => (
            <SlipBox
              {...props}
              label={label}
              htmlFor={id}
              tone={problem ? "wrong" : "plain"}
              className="flex-1 cursor-text"
            >
              <Combobox.Chips className="flex flex-wrap items-center gap-1.5">
                {picked.map((file) => (
                  <Chosen key={file.id} file={file} />
                ))}
                <Combobox.Input
                  ref={input}
                  id={id}
                  placeholder={picked.length ? "Add another file" : "Choose files"}
                  aria-invalid={problem ? true : undefined}
                  aria-describedby={problem ? `${id}-problem` : undefined}
                  className={cx(slipInput, "h-8 w-auto min-w-32 flex-1")}
                />
              </Combobox.Chips>
              {problem && (
                <p id={`${id}-problem`} className="text-sm text-wrong">
                  {problem}
                </p>
              )}
            </SlipBox>
          )}
        />
        <Combobox.Portal>
          <Combobox.Positioner sideOffset={4} align="start" className="z-40 outline-none">
            <Combobox.Popup className="max-h-[min(var(--available-height),25rem)] w-[max(var(--anchor-width),20rem)] max-w-(--available-width) overflow-y-auto overscroll-contain rounded-box border border-rule-strong bg-paper shadow-above transition-opacity duration-150 data-ending-style:opacity-0 data-starting-style:opacity-0">
              <Combobox.Status>
                {files.isError ? (
                  <p className="px-3 py-3 text-wrong">{messageOf(files.error)}</p>
                ) : files.isPending ? (
                  <p className="px-3 py-3">Looking for files</p>
                ) : null}
              </Combobox.Status>
              <Combobox.Empty>
                {files.data && (
                  <p className="px-3 py-3">
                    {filename ? "No file has this in its name." : "There are no files yet."}
                  </p>
                )}
              </Combobox.Empty>
              <Combobox.List className={files.isPlaceholderData ? "opacity-60" : undefined}>
                {(file: Document) => (
                  <Choice
                    key={file.id}
                    file={file}
                    reason={
                      elsewhere.some((one) => one.id === file.id)
                        ? "On the other side"
                        : reasonAgainst(file)
                    }
                  />
                )}
              </Combobox.List>
              {files.hasNextPage && (
                <p className="border-rule border-t px-3 py-2 text-sm">
                  These are the newest. Type a part of the name to find others.
                </p>
              )}
            </Combobox.Popup>
          </Combobox.Positioner>
        </Combobox.Portal>
      </Combobox.Root>
    </div>
  );
}

/** Why a file can't be compared, or null if it can. */
function reasonAgainst({ status, records }: Document): string | null {
  if (isUnfinished(status) || status === "failed") return DOCUMENT_STATUS[status].text;
  return records ? null : "No invoices";
}

function Chosen({ file }: { file: Document }) {
  return (
    <Combobox.Chip
      aria-label={file.filename}
      className="flex h-8 min-w-0 max-w-full items-center gap-1.5 rounded-box bg-rail pr-1 pl-2 text-print data-highlighted:outline-2 data-highlighted:outline-ink-strong"
    >
      <FileIcon kind={file.kind} size={15} />
      <span className="truncate">{file.filename}</span>
      <Combobox.ChipRemove
        aria-label={`Take out ${file.filename}`}
        className="grid size-6 shrink-0 place-items-center rounded-box text-ink-strong hover:bg-rail-strong"
      >
        <X aria-hidden size={15} strokeWidth={2} />
      </Combobox.ChipRemove>
    </Combobox.Chip>
  );
}

function Choice({ file, reason }: { file: Document; reason: string | null }) {
  return (
    <Combobox.Item
      value={file}
      disabled={reason !== null}
      className={cx(
        "grid cursor-pointer grid-cols-[1.125rem_minmax(0,1fr)_auto] items-center gap-x-2 border-rule border-b px-3 py-2 outline-none last:border-b-0",
        "data-disabled:cursor-default data-highlighted:bg-rail data-selected:font-medium",
      )}
    >
      <FileIcon kind={file.kind} />
      <span className={cx("truncate", reason ? "text-ink-strong" : "text-print")}>
        {file.filename}
      </span>
      <span className="flex items-center gap-2 font-normal text-ink-strong text-sm">
        {reason ?? count(file.records, "invoice")}
        <span className="grid size-4 place-items-center">
          <Combobox.ItemIndicator>
            <Check aria-hidden size={16} strokeWidth={2.2} />
          </Combobox.ItemIndicator>
        </span>
      </span>
      <span className="col-start-2 text-ink text-xs">{ago(file.uploaded_at)}</span>
    </Combobox.Item>
  );
}
