import type { Document, FileKind } from "@/lib/api/types";
import { ago, count, duration, fileSize } from "@/lib/format";
import { isWorkbook } from "@/lib/kind";

const KINDS: Record<FileKind, string> = {
  pdf: "PDF",
  image: "Image",
  spreadsheet: "Workbook",
  csv: "CSV file",
};

/** What is known about a file as such, in two sentences. */
export function aboutFile(document: Document, now?: Date): string {
  const { kind, page_count: pages, uploaded_by: who } = document;
  const counted = !isWorkbook(kind) && pages && (pages > 1 || kind === "pdf");
  const inside = counted ? ` with ${count(pages, "page")}` : "";
  const by = who ? ` by ${who}` : "";
  const seconds = secondsToRead(document);
  const read = seconds === null ? "" : `, read in ${duration(seconds)}`;
  const uploaded = `Uploaded ${ago(document.uploaded_at, now)}${by}${read}.`;
  return `${KINDS[kind]}${inside}, ${fileSize(document.size_bytes)}. ${uploaded}`;
}

/** Not after a second run, which may have read no more than a page that had failed. */
function secondsToRead({ status, run, started_at, finished_at }: Document): number | null {
  if (run > 1 || (status !== "completed" && status !== "needs_review")) return null;
  if (!started_at || !finished_at) return null;
  return Math.max(0, Date.parse(finished_at) - Date.parse(started_at)) / 1000;
}
