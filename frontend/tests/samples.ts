import type {
  ComparedInvoice,
  ComparisonDetail,
  Document,
  Field,
  FieldName,
  Hit,
  Invoice,
  InvoiceDetail,
  Issue,
  Job,
  LineItem,
  PageSummary,
  Pair,
} from "../src/lib/api/types";

/** Answers as the API gives them, to change where a test cares. */

export function aDocument(change: Partial<Document> = {}): Document {
  return {
    id: "00000000-0000-4000-8000-000000000001",
    filename: "march.pdf",
    kind: "pdf",
    size_bytes: 120_000,
    status: "completed",
    stage: null,
    run: 1,
    page_count: 3,
    pages_done: 3,
    pages_failed: 0,
    invoices_expected: 1,
    invoices_done: 1,
    error_code: null,
    error_message: null,
    uploaded_at: "2026-05-20T10:00:00Z",
    started_at: "2026-05-20T10:00:01Z",
    finished_at: "2026-05-20T10:00:04Z",
    indexed: true,
    uploaded_by: "Robin",
    records: 1,
    waiting: 0,
    first_record: null,
    ...change,
  };
}

export function aField(value: string | null = null, change: Partial<Field> = {}): Field {
  return {
    value,
    status: value === null ? "missing" : "found",
    confidence: value === null ? 0 : 0.95,
    evidence: value === null ? null : { page: 1, quote: value, box: [0.1, 0.1, 0.3, 0.12] },
    note: null,
    ...change,
  };
}

export function aLine(change: Partial<LineItem> = {}): LineItem {
  return {
    description: null,
    quantity: null,
    unit_price: null,
    discount_rate: null,
    discount: null,
    tax_rate: null,
    tax: null,
    amount: null,
    evidence: null,
    status: {},
    ...change,
  };
}

export function anInvoice({
  fields,
  ...change
}: Partial<Omit<InvoiceDetail, "fields">> & {
  fields?: Partial<Record<FieldName, Field>>;
} = {}): InvoiceDetail {
  const all = {
    invoice_number: aField(),
    invoice_date: aField(),
    supplier_name: aField(),
    customer_name: aField(),
    currency: aField("EUR"),
    subtotal: aField(),
    discount: aField(),
    shipping: aField(),
    tax: aField(),
    total: aField(),
    ...fields,
  };
  return {
    id: "00000000-0000-4000-8000-0000000000a1",
    document_id: "00000000-0000-4000-8000-000000000001",
    first_page: 1,
    last_page: 1,
    sheet: null,
    row: null,
    document_type: "invoice",
    invoice_number: all.invoice_number.value,
    invoice_date: all.invoice_date.value,
    supplier_name: all.supplier_name.value,
    customer_name: all.customer_name.value,
    currency: all.currency.value,
    total: all.total.value,
    review_status: "needs_review",
    version: 1,
    fields: all,
    line_items: [],
    issues: [],
    document: {
      id: "00000000-0000-4000-8000-000000000001",
      filename: "march.pdf",
      kind: "pdf",
      status: "needs_review",
      page_count: 3,
    },
    model: "some-model",
    reviewed_by: null,
    reviewed_at: null,
    created_at: "2026-05-20T10:00:04Z",
    ...change,
  };
}

export function aPage(change: Partial<PageSummary> = {}): PageSummary {
  return {
    number: 1,
    source: "text",
    label: null,
    first_row: null,
    last_row: null,
    ocr_confidence: null,
    warnings: [],
    hard_to_read: false,
    error_code: null,
    error_message: null,
    ...change,
  };
}

export function anIssue(change: Partial<Issue> = {}): Issue {
  return {
    id: `issue ${change.code} ${change.field}`,
    code: "uncertain_value",
    severity: "warning",
    field: null,
    message: "Please check this.",
    expected: null,
    actual: null,
    related: null,
    dismissed: false,
    ...change,
  };
}

/** The invoice as it appears in lists, with only the most important values. */
export function aRow(change: Partial<Invoice> = {}): Invoice {
  return {
    id: "00000000-0000-4000-8000-0000000000a1",
    document_id: "00000000-0000-4000-8000-000000000001",
    first_page: 1,
    last_page: 1,
    sheet: null,
    row: null,
    document_type: "invoice",
    invoice_number: "INV-7",
    invoice_date: "2026-04-03",
    supplier_name: "Acme Ltd",
    customer_name: "Buyer Inc",
    currency: "EUR",
    total: "1200.00",
    review_status: "passed",
    version: 1,
    ...change,
  };
}

/** A page that was found. With the id of a record it is an invoice. */
export function aHit(change: Partial<Hit> = {}): Hit {
  return {
    document_id: "00000000-0000-4000-8000-000000000001",
    filename: "march.pdf",
    kind: "pdf",
    page: 1,
    sheet: null,
    row: null,
    snippet: [],
    record_id: null,
    document_type: change.record_id ? "invoice" : null,
    invoice_number: null,
    invoice_date: null,
    supplier_name: null,
    customer_name: null,
    total: null,
    currency: null,
    status: change.record_id ? "passed" : null,
    ...change,
  };
}

/** One file on each side, with nothing between them until a test says so. */
export function aComparison(change: Partial<ComparisonDetail> = {}): ComparisonDetail {
  return {
    id: "00000000-0000-4000-8000-0000000000c1",
    name: "ours.pdf against theirs.pdf",
    left: [{ id: "left", filename: "ours.pdf", invoices: 1 }],
    right: [{ id: "right", filename: "theirs.pdf", invoices: 1 }],
    summary: {
      matched: 0,
      mismatched: 0,
      left_only: 0,
      right_only: 0,
      left_total: {},
      right_total: {},
    },
    created_at: "2026-05-20T10:00:00Z",
    outdated: false,
    ...change,
  };
}

export function aSide(change: Partial<ComparedInvoice> = {}): ComparedInvoice {
  return {
    record_id: "r1",
    document_id: "left",
    filename: "ours.pdf",
    page: 1,
    sheet: null,
    row: null,
    invoice_number: "INV-7",
    invoice_date: "2026-04-03",
    supplier_name: "Acme Ltd",
    customer_name: null,
    currency: "EUR",
    subtotal: "1000.00",
    tax: "200.00",
    total: "1200.00",
    ...change,
  };
}

export function aPair(change: Partial<Pair> = {}): Pair {
  return {
    position: 1,
    status: "matched",
    matched_on: "invoice number",
    left: aSide(),
    right: aSide({ record_id: "r2", document_id: "right", filename: "theirs.pdf" }),
    differences: [],
    not_compared: [],
    ...change,
  };
}

export function aJob(change: Partial<Job> = {}): Job {
  return {
    id: "00000000-0000-7000-8000-0000000000d1",
    document_id: "00000000-0000-4000-8000-000000000001",
    filename: "march.pdf",
    document_kind: "pdf",
    kind: "read",
    first_page: 1,
    last_page: 4,
    part: 1,
    status: "failed",
    attempt: 1,
    error_code: "worker_lost",
    error_message: "The worker stopped before it was finished.",
    created_at: "2026-05-20T10:00:00Z",
    available_at: "2026-05-20T10:00:00Z",
    started_at: "2026-05-20T10:00:01Z",
    finished_at: "2026-05-20T10:00:04Z",
    ...change,
  };
}
