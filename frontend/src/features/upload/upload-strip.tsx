"use client";

import { useQuery } from "@tanstack/react-query";
import { Check, CircleAlert, CopyCheck, Upload } from "lucide-react";
import Link from "next/link";
import { type RefObject, useEffect, useId } from "react";
import { Button, buttonClass } from "@/components/button";
import { optionsQuery } from "@/lib/api/queries";
import { cx } from "@/lib/cx";
import { count } from "@/lib/format";
import { isOnItsWay, kinds, summary, type UploadItem } from "./queue";
import { useUploads } from "./uploads";

const DONE_MS = 4_000;

/** Where files come in, and what became of the last ones. */
export function UploadStrip({ picker }: { picker: RefObject<HTMLInputElement | null> }) {
  const { items } = useUploads();
  return (
    <>
      <Pickers picker={picker} />
      {items.length ? <Progress items={items} /> : <Invitation picker={picker} />}
    </>
  );
}

function Pickers({ picker }: { picker: RefObject<HTMLInputElement | null> }) {
  const { add } = useUploads();
  const options = useQuery(optionsQuery);
  return (
    <input
      ref={picker}
      type="file"
      multiple
      hidden
      aria-label="Files to upload"
      accept={options.data?.extensions.join(",")}
      onChange={(event) => {
        void add(event.target.files ?? []);
        // So that the same file can be chosen again.
        event.target.value = "";
      }}
    />
  );
}

function Invitation({ picker }: { picker: RefObject<HTMLInputElement | null> }) {
  const { add } = useUploads();
  const options = useQuery(optionsQuery);
  const folder = useId();
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border border-rule-strong border-dashed px-4 py-3 pointer-coarse:border-0 pointer-coarse:p-0">
      <Upload aria-hidden size={18} className="shrink-0 text-ink pointer-coarse:hidden" />
      {/* With a finger nothing can be dropped, and the button above does the rest. */}
      <p className="pointer-coarse:hidden">
        Drop files anywhere in this window, or{" "}
        <button
          type="button"
          className="font-medium underline hover:no-underline"
          onClick={() => picker.current?.click()}
        >
          choose files
        </button>{" "}
        or{" "}
        <label
          htmlFor={folder}
          className="cursor-pointer font-medium underline focus-within:outline-2 focus-within:outline-ink-strong hover:no-underline"
        >
          a folder
          <input
            id={folder}
            type="file"
            className="sr-only"
            // React has no name for this attribute in its types.
            {...{ webkitdirectory: "" }}
            onChange={(event) => {
              void add(event.target.files ?? []);
              event.target.value = "";
            }}
          />
        </label>
        .
      </p>
      {options.data && (
        <p className="text-ink">
          {kinds(options.data.extensions, "and")}, up to {options.data.max_upload_mb} MB each.
        </p>
      )}
    </div>
  );
}

function Progress({ items }: { items: readonly UploadItem[] }) {
  const { queue } = useUploads();
  const moving = items.some(isOnItsWay);
  const troubled = items.filter(
    ({ state }) => state === "duplicate" || state === "rejected" || state === "failed",
  );
  const size = items.reduce((sum, item) => sum + item.size, 0);
  const sent = items.reduce((sum, item) => sum + item.size * item.progress, 0);
  const settled = !moving && !troubled.length;

  useEffect(() => {
    if (!settled) return;
    const timer = setTimeout(() => queue.clear(), DONE_MS);
    return () => clearTimeout(timer);
  }, [settled, queue]);

  return (
    <section aria-label="Uploads" className="border border-rule-strong bg-paper">
      <div className="flex min-h-12 flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2">
        {moving ? (
          <Upload aria-hidden size={18} className="shrink-0 text-ink" />
        ) : (
          <Check aria-hidden size={18} className="shrink-0 text-ink" />
        )}
        <p role="status" className="font-medium figures">
          {settled ? `${count(items.length, "file")} uploaded` : summary(items)}
        </p>
        {moving && (
          <span
            role="progressbar"
            aria-label="Uploaded"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={size ? Math.round((sent / size) * 100) : 0}
            className="h-2 min-w-32 flex-1 border border-rule-strong bg-wash"
          >
            <span
              className="block h-full bg-press transition-[width] duration-200"
              style={{ width: `${size ? (sent / size) * 100 : 0}%` }}
            />
          </span>
        )}
        {!moving && (
          <Button size="small" look="quiet" className="ml-auto" onClick={() => queue.clear()}>
            Clear
          </Button>
        )}
      </div>
      {troubled.length > 0 && (
        <ul className="max-h-64 overflow-y-auto">
          {troubled.map((item) => (
            <Trouble key={item.key} item={item} />
          ))}
        </ul>
      )}
    </section>
  );
}

function Trouble({ item }: { item: UploadItem }) {
  const { queue } = useUploads();
  const there = item.state === "duplicate";
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 border-rule border-t px-4 py-2">
      {there ? (
        <CopyCheck aria-hidden size={17} className="shrink-0 text-ink" />
      ) : (
        <CircleAlert aria-hidden size={17} className="shrink-0 text-wrong" />
      )}
      <p className="min-w-0 flex-1 basis-64">
        <span className="break-all font-medium text-print">{item.name}</span>{" "}
        <span className={cx(there ? "text-ink-strong" : "text-wrong")}>{item.message}</span>
      </p>
      {there && item.documentId && (
        <>
          <Link href={`/documents/${item.documentId}`} className={buttonClass({ size: "small" })}>
            Open it
          </Link>
          <Button size="small" onClick={() => queue.sendAgain(item.key, { force: true })}>
            Upload anyway
          </Button>
        </>
      )}
      {item.state === "failed" && (
        <Button size="small" onClick={() => queue.sendAgain(item.key)}>
          Try again
        </Button>
      )}
    </li>
  );
}
