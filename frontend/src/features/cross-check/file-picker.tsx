"use client";

import { Combobox } from "@base-ui/react/combobox";
import { useInfiniteQuery } from "@tanstack/react-query";
import { Check, ListPlus, LoaderCircle, X } from "lucide-react";
import { type RefObject, useId, useState } from "react";
import { Button } from "@/components/button";
import { FileIcon } from "@/components/file-icon";
import { messageOf } from "@/components/problem-note";
import { SlipBox, slipInput } from "@/components/slip";
import { documentsQuery } from "@/lib/api/queries";
import type { Document } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { ago, count, number } from "@/lib/format";
import { useDebounced } from "@/lib/use-debounced";
import { leftOut, reasonAgainst } from "./comparable";
import { useAllFiles } from "./use-all-files";

/** The last entry of the list, which stands for every file that the typed name fits. */
const ALL = "all files";
type Choosable = Document | typeof ALL;

/** Of more files than this, only the first ones are shown. */
const FEW = 8;
const FIRST = 6;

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
  input: RefObject<HTMLInputElement | null>;
}) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const filename = useDebounced(typed.trim(), 200);
  const files = useInfiniteQuery(documentsQuery(filename ? { filename } : {}));
  const found = files.data?.pages[0]?.items ?? [];

  const all = useAllFiles((every) => {
    const taken = new Set([...picked, ...elsewhere].map((file) => file.id));
    onPicked([...picked, ...every.filter((file) => !taken.has(file.id))]);
  });

  const there = new Set(picked.map((file) => file.id));
  const others = new Set(elsewhere.map((file) => file.id));
  const reasons = new Map(
    found.map((file) => [file.id, others.has(file.id) ? "On the other side" : reasonAgainst(file)]),
  );
  const free = found.filter((file) => !reasons.get(file.id) && !there.has(file.id));
  const items: Choosable[] = files.hasNextPage || free.length > 1 ? [...found, ALL] : found;

  const shown = picked.length > FEW ? picked.slice(0, FIRST) : picked;
  const wrong = all.isError ? messageOf(all.error) : problem;

  return (
    <div className="flex min-w-0 flex-col bg-paper">
      <Combobox.Root
        multiple
        open={open}
        onOpenChange={setOpen}
        items={items}
        filter={null}
        value={picked as Choosable[]}
        onValueChange={(next, { reason }) => {
          // Pressed while the list is closed, this key would take out every file at once.
          if (reason === "escape-key") return;
          if (next.includes(ALL)) {
            // The list empties the box when it closes. What was typed is needed again if too many
            // files have it in their name.
            all.mutate(filename, { onError: () => setTyped(filename) });
            setOpen(false);
            return;
          }
          all.reset();
          onPicked(next.filter((one) => one !== ALL));
          setTyped("");
        }}
        inputValue={typed}
        onInputValueChange={(next) => {
          if (all.isError) all.reset();
          setTyped(next);
        }}
        itemToStringLabel={(item) => (item === ALL ? "" : item.filename)}
        itemToStringValue={idOf}
        isItemEqualToValue={(one, other) => idOf(one) === idOf(other)}
        autoHighlight
      >
        <Combobox.InputGroup
          render={(props) => (
            <SlipBox
              {...props}
              label={label}
              htmlFor={id}
              aside={
                picked.length > 1 && <span className="figures">{count(picked.length, "file")}</span>
              }
              tone={wrong ? "wrong" : "plain"}
              className="flex-1 cursor-text"
            >
              <Combobox.Chips className="flex flex-wrap items-center gap-1.5">
                {shown.map((file) => (
                  <Chosen key={file.id} file={file} />
                ))}
                {shown.length < picked.length && (
                  <span className="flex items-center gap-1.5 text-print">
                    and {number(picked.length - shown.length)} more
                    <Button
                      look="quiet"
                      size="small"
                      onClick={() => {
                        all.reset();
                        onPicked([]);
                        input.current?.focus();
                      }}
                    >
                      Take out all
                    </Button>
                  </span>
                )}
                <Combobox.Input
                  ref={input}
                  id={id}
                  placeholder={picked.length ? "Add another file" : "Choose files"}
                  aria-invalid={wrong ? true : undefined}
                  aria-describedby={wrong ? `${id}-problem` : undefined}
                  className={cx(slipInput, "h-8 w-auto min-w-32 flex-1")}
                />
              </Combobox.Chips>
              <div role="status" className="text-sm">
                {all.isPending ? (
                  <p className="flex items-start gap-2">
                    <LoaderCircle
                      aria-hidden
                      size={15}
                      strokeWidth={2}
                      className="mt-0.5 shrink-0 animate-spin"
                    />
                    Looking for {allNamed(all.variables)}
                  </p>
                ) : (
                  all.data && all.data.others.length > 0 && <p>{leftOut(all.data.others)}</p>
                )}
              </div>
              {wrong && (
                <p id={`${id}-problem`} className="text-sm text-wrong">
                  {wrong}
                </p>
              )}
            </SlipBox>
          )}
        />
        <Combobox.Portal>
          <Combobox.Positioner sideOffset={4} align="start" className="z-40 outline-none">
            <Combobox.Popup className="scroll-pb-12 max-h-[min(var(--available-height),25rem)] w-[max(var(--anchor-width),20rem)] max-w-(--available-width) overflow-y-auto overscroll-contain rounded-box border border-rule-strong bg-paper shadow-above transition-opacity duration-150 data-ending-style:opacity-0 data-starting-style:opacity-0">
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
                {(item: Choosable) =>
                  item === ALL ? (
                    <Combobox.Item
                      key={ALL}
                      value={ALL}
                      disabled={all.isPending}
                      className="sticky bottom-0 flex cursor-pointer items-start gap-2 border-rule-strong border-t bg-paper px-3 py-2.5 font-medium text-ink-strong outline-none data-highlighted:bg-rail"
                    >
                      <ListPlus
                        aria-hidden
                        size={18}
                        strokeWidth={1.9}
                        className="mt-px shrink-0"
                      />
                      <span className="min-w-0 break-words">Choose {allNamed(filename)}</span>
                    </Combobox.Item>
                  ) : (
                    <Choice key={item.id} file={item} reason={reasons.get(item.id) ?? null} />
                  )
                }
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

const idOf = (item: Choosable) => (item === ALL ? ALL : item.id);

const allNamed = (filename: string) =>
  filename ? `all files with “${filename}” in the name` : "all files";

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
