import type { DocumentType, FileKind } from "@/lib/api/types";

/** What an entry is, in the words of whoever reads it. */
export const TYPES: Record<DocumentType, string> = {
  invoice: "Invoice",
  credit_note: "Credit note",
  receipt: "Receipt",
  ledger_entry: "Ledger entry",
};

/** Workbooks have sheets and rows where anything printed has pages. */
export function isWorkbook(kind: FileKind): boolean {
  return kind === "spreadsheet" || kind === "csv";
}

/** What the inside of a file is called. */
export const INSIDE: Record<FileKind, string> = {
  pdf: "Pages",
  image: "Pages",
  spreadsheet: "Sheets",
  csv: "Content",
};
