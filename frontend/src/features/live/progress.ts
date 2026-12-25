import type { Document } from "@/lib/api/types";

/** What the server says each time a document moves on. */
export type Progress = Pick<
  Document,
  | "id"
  | "status"
  | "stage"
  | "run"
  | "page_count"
  | "pages_done"
  | "pages_failed"
  | "invoices_expected"
  | "invoices_done"
  | "error_message"
  | "indexed"
>;

export type News = Progress | { id: string; status: "deleted" };

export function isUnfinished(status: Document["status"]): boolean {
  return status === "queued" || status === "processing";
}

/**
 * Brings a document up to date. Several workers report on the same one, so news can arrive in
 * the wrong order: within a run, counts only go up and a finished document stays finished.
 */
export function mergeProgress<T extends Document>(document: T, news: Progress): T {
  if (news.run < document.run) return document;
  if (news.run > document.run) return { ...document, ...news };
  if (isUnfinished(news.status) && !isUnfinished(document.status)) return document;
  return {
    ...document,
    ...news,
    page_count: news.page_count ?? document.page_count,
    invoices_expected: news.invoices_expected ?? document.invoices_expected,
    pages_done: Math.max(news.pages_done, document.pages_done),
    pages_failed: Math.max(news.pages_failed, document.pages_failed),
    invoices_done: Math.max(news.invoices_done, document.invoices_done),
    indexed: news.indexed || document.indexed,
  };
}
