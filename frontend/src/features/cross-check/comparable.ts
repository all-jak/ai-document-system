import { DOCUMENT_STATUS } from "@/components/status";
import { isUnfinished } from "@/features/live/progress";
import type { Document } from "@/lib/api/types";
import { count, listing } from "@/lib/format";

/** Why a file can't be compared, or null if it can. */
export function reasonAgainst({ status, records }: Document): string | null {
  if (isUnfinished(status) || status === "failed") return DOCUMENT_STATUS[status].text;
  return records ? null : "No invoices";
}

/** What was not taken when somebody asked for all files. */
export function leftOut(files: readonly Document[]): string {
  const unread = files.filter(({ status }) => isUnfinished(status)).length;
  const failed = files.filter(({ status }) => status === "failed").length;
  const empty = files.length - unread - failed;
  const kinds = [
    unread > 0 && `${count(unread, "file")} still being read`,
    failed > 0 && count(failed, "failed file"),
    empty > 0 && `${count(empty, "file")} without invoices`,
  ].filter((kind) => kind !== false);
  return `Left out: ${listing(kinds)}.`;
}
