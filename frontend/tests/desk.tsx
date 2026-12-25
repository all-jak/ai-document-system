import { screen } from "@testing-library/react";
import { afterEach } from "vitest";
import { ReviewScreen } from "../src/features/review/review-screen";
import { forget } from "../src/features/review/use-draft";
import type { InvoiceDetail, Role } from "../src/lib/api/types";
import { fakeApi } from "./api";
import "./clock";
import { aField, aLine, anInvoice, anIssue, aPage } from "./samples";
import { show } from "./show";

/** An invoice under review, with an API that remembers what is done to it. */

export const api = fakeApi();
export const NEXT = "00000000-0000-4000-8000-0000000000b2";

/** Its supplier was hard to read, and its total is off by a hundred. */
export const flagged = anInvoice({
  fields: {
    supplier_name: aField("Acme Ltd", { status: "uncertain" }),
    invoice_number: aField("INV-7"),
    invoice_date: aField("2026-04-03"),
    subtotal: aField("1000.00"),
    tax: aField("200.00"),
    total: aField("1300.00"),
  },
  line_items: [
    aLine({ description: "Paper", quantity: "4", unit_price: "250", amount: "1000.00" }),
  ],
  issues: [
    anIssue({
      code: "total_mismatch",
      severity: "error",
      field: "total",
      message: "Subtotal plus tax is 1,200.00, but the total says 1,300.00.",
    }),
    anIssue({ field: "supplier_name", message: "The supplier name may be wrong." }),
  ],
});

export const clean = anInvoice({
  ...flagged,
  review_status: "passed",
  fields: { ...flagged.fields, supplier_name: aField("Acme Ltd"), total: aField("1200.00") },
  issues: [],
});

let id = 0;

// Changes that aren't saved are remembered by invoice, and nobody comes back to these.
afterEach(() => {
  for (let one = 1; one <= id; one++) forget(`invoice-${one}`);
});

/** Lets the API know an invoice, and remember what is done to it. */
export function serve(invoice: InvoiceDetail, { own = true } = {}) {
  const record = own ? { ...invoice, id: `invoice-${++id}` } : invoice;
  const path = `/v1/records/${record.id}`;
  let stored = record;
  api.answer({
    [`GET ${path}`]: () => stored,
    [`PATCH ${path}`]: () => {
      stored = { ...clean, id: record.id, version: stored.version + 1 };
      return stored;
    },
    [`POST ${path}/decision`]: ({ body }) => {
      const { decision } = body as { decision: string };
      const review_status = decision === "open" ? "needs_review" : decision;
      stored = { ...stored, review_status, version: stored.version + 1 } as InvoiceDetail;
      return stored;
    },
    "GET /v1/review/next": () => ({ record_id: NEXT, document_id: "d", waiting: 3 }),
    "GET /v1/options": () => ({
      max_upload_mb: 250,
      max_files_per_upload: 100,
      extensions: [".pdf"],
      currencies: ["CHF", "EUR", "USD"],
    }),
    [`GET /v1/documents/${record.document_id}/pages`]: () => [
      aPage({ source: "sheet", label: "Ledger", first_row: 1, last_row: 40 }),
    ],
    [`GET /v1/documents/${record.document_id}/pages/1`]: () => ({
      number: 1,
      source: "text",
      label: null,
      width: 595,
      height: 842,
      words: [],
      cells: [],
      warnings: [],
      ocr_confidence: null,
      error_code: null,
      error_message: null,
    }),
  });
  const sent = (method: string) =>
    api.asked.filter((one) => one.method === method && one.path.startsWith(path));
  return { record, path, sent };
}

export function open(invoice: InvoiceDetail, { role = "reviewer" as Role, own = true } = {}) {
  const served = serve(invoice, { own });
  return { ...show(<ReviewScreen id={served.record.id} />, role), ...served };
}

export const box = (name: string) => screen.findByRole("textbox", { name });
export const button = (name: string) => screen.getByRole("button", { name });

/** An answer that comes when the test says so. */
export function later() {
  let give: (answer: unknown) => void = () => {};
  const answer = new Promise((resolve) => {
    give = resolve;
  });
  return { answer, give: (answer: unknown) => give(answer) };
}
