import Link from "next/link";
import type { ReactNode } from "react";
import { Blank, Loading } from "@/components/blank";
import { FileIcon } from "@/components/file-icon";
import { th } from "@/components/list";
import type { FileKind } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { ago, exactTime } from "@/lib/format";

/** On a phone, what a table shows side by side stands below the name of the file. */
const row =
  "border-rule border-b last:border-b-0 max-sm:grid max-sm:grid-cols-[minmax(0,1fr)_auto]";
const cell = "px-3 py-2.5 align-top max-sm:px-4 max-sm:py-0";

export type StepRow = {
  key: string;
  document: { id: string; filename: string; kind: FileKind };
  what: ReactNode;
  at: string | null;
  action?: ReactNode;
};

export function StepTable({
  label,
  what,
  when,
  rows,
}: {
  label: string;
  /** What the second and the third column are about. */
  what: string;
  when: string;
  rows: readonly StepRow[];
}) {
  const actions = rows.some(({ action }) => action);
  return (
    <table aria-label={label} className="w-full max-sm:block">
      <Head what={what} when={when} actions={actions} />
      <tbody className="max-sm:block">
        {rows.map(({ key, document, what: content, at, action }) => (
          <tr key={key} className={row}>
            <td className={cx(cell, "max-w-0 sm:w-[30%] sm:pl-4 max-sm:max-w-none max-sm:pt-2.5")}>
              <Link
                href={`/documents/${document.id}`}
                className="flex items-center gap-2 font-medium text-print hover:underline"
              >
                <FileIcon kind={document.kind} />
                <span className="truncate" title={document.filename}>
                  {document.filename}
                </span>
              </Link>
            </td>
            <td
              className={cx(
                cell,
                "max-sm:col-span-2 max-sm:row-start-2 max-sm:pt-0.5",
                action ? "max-sm:pb-2" : "max-sm:pb-2.5",
              )}
            >
              {content}
            </td>
            <td
              className={cx(
                cell,
                "whitespace-nowrap max-sm:pt-2.5 max-sm:text-sm sm:text-right",
                !actions && "sm:pr-4",
              )}
            >
              {at && (
                <time dateTime={at} title={exactTime(at)}>
                  {ago(at)}
                </time>
              )}
            </td>
            {actions && (
              <td className="px-3 py-1.5 text-right align-top max-sm:col-span-2 max-sm:row-start-3 max-sm:px-4 max-sm:pt-0 max-sm:pb-3 max-sm:text-left sm:pr-4">
                {action}
              </td>
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Head({ what, when, actions }: { what: string; when: string; actions: boolean }) {
  return (
    <thead className="border-rule-strong border-b max-sm:sr-only">
      <tr>
        <th scope="col" className={cx(th, "sm:pl-4")}>
          File
        </th>
        <th scope="col" className={th}>
          {what}
        </th>
        <th scope="col" className={cx(th, "text-right", !actions && "sm:pr-4")}>
          {when}
        </th>
        {actions && (
          <th scope="col" className={cx(th, "sm:pr-4")}>
            <span className="sr-only">What can be done</span>
          </th>
        )}
      </tr>
    </thead>
  );
}

export function StepBlanks() {
  return (
    <div>
      <Loading what="the list" />
      {["w-3/5", "w-2/5", "w-1/2"].map((width) => (
        <div key={width} className="flex gap-6 border-rule border-b px-4 py-3 last:border-b-0">
          <Blank className="h-5 w-[26%]" />
          <span className="flex-1">
            <Blank className={cx("h-5", width)} />
          </span>
          <Blank className="h-5 w-16" />
        </div>
      ))}
    </div>
  );
}
