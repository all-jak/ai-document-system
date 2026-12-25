import type { Document } from "@/lib/api/types";
import { count } from "@/lib/format";
import { isUnfinished } from "../live/progress";

/** What a file holds, in one line, and where to see it. */
export function inside(document: Document): { text: string; href: string | null } {
  const { records, waiting, first_record: first, status } = document;
  if (status === "failed" && document.error_message) {
    return { text: document.error_message, href: null };
  }
  if (records > 1) {
    const more = waiting ? `, ${waiting} to review` : "";
    return { text: count(records, "invoice") + more, href: `/documents/${document.id}` };
  }
  if (first) {
    const known = [first.supplier_name, first.invoice_number].filter(Boolean);
    return { text: known.join(", ") || "One invoice, not named", href: `/review/${first.id}` };
  }
  return { text: isUnfinished(status) ? "" : "No invoice found", href: null };
}

/** What nobody knows about yet, because some of the pages couldn't be read. */
export function unreadIn(document: Document): { text: string; href: string } | null {
  const { id, status, pages_failed: failed } = document;
  // A file that failed as a whole gives its reason already.
  if (!failed || status === "failed") return null;
  return { text: `${count(failed, "page")} couldn’t be read`, href: `/documents/${id}?view=pages` };
}
