import { describe, expect, it } from "vitest";
import type { Issue } from "@/lib/api/types";
import { aField, aLine, anInvoice, anIssue } from "../../../tests/samples";
import { EMPTY, edit } from "./draft";
import { inkOf, isOutdated, lookOf, marksOf, noteOn, unclearLines } from "./look";

function issue(code: string, field: string, severity: Issue["severity"] = "error"): Issue {
  return {
    id: code + field,
    code,
    field,
    severity,
    message: code,
    expected: null,
    actual: null,
    dismissed: false,
  };
}

const invoice = anInvoice({
  fields: {
    supplier_name: aField("Acme Ltd"),
    customer_name: aField("Beta GmbH", { status: "uncertain", note: "Two names fit." }),
    invoice_number: aField(),
    invoice_date: aField(null, {
      status: "invalid",
      evidence: { page: 1, quote: "3O/O4/26", box: [0.5, 0.1, 0.6, 0.12] },
    }),
    currency: aField("EUR", { status: "corrected" }),
    subtotal: aField("100.00", {
      evidence: { page: 2, quote: "100,00", box: [0.7, 0.5, 0.8, 0.52] },
    }),
    total: aField("150.00"),
  },
  line_items: [
    aLine({ amount: "100.00", evidence: { page: 2, quote: "Paper", box: [0.1, 0.3, 0.9, 0.32] } }),
    aLine({ amount: "9.00" }),
  ],
  issues: [
    issue("missing_field", "invoice_number"),
    issue("total_mismatch", "total"),
    issue("line_amount_mismatch", "line_items.0.amount"),
    issue("missing_field", "tax", "info"),
  ],
});

const look = (name: string, draft = EMPTY) => lookOf(invoice, draft, name);

describe("the ink of a value", () => {
  it("is black when it was read without doubt", () => {
    expect(look("supplier_name")).toBe("read");
    expect(look("subtotal")).toBe("read");
    expect(look("line_items.1.amount")).toBe("read");
  });

  it("is highlighted when it is unclear or should be there and isn't", () => {
    expect(look("customer_name")).toBe("look");
    expect(look("invoice_date")).toBe("look");
    expect(look("invoice_number")).toBe("look");
  });

  it("is red when it doesn't add up", () => {
    expect(look("total")).toBe("wrong");
    expect(look("line_items.0.amount")).toBe("wrong");
    expect(look("line_items.0.quantity")).toBe("read");
  });

  it("is blue when a person wrote it, changed it or confirmed it", () => {
    expect(look("currency")).toBe("person");
    const typed = edit(invoice, EMPTY, { type: "field", name: "total", text: "100" });
    expect(look("total", typed)).toBe("person");
    const confirmed = edit(invoice, EMPTY, { type: "confirm", name: "customer_name" });
    expect(look("customer_name", confirmed)).toBe("person");
    const line = edit(invoice, EMPTY, { type: "line", index: 0, name: "amount", text: "9" });
    expect(look("line_items.0.amount", line)).toBe("person");
    expect(look("line_items.1.amount", line)).toBe("read");
  });

  it("isn't red any more once something that it was compared with has changed", () => {
    const price = edit(invoice, EMPTY, { type: "line", index: 0, name: "unit_price", text: "10" });
    expect(look("line_items.0.amount", price)).toBe("read");
    expect(look("total", price)).toBe("wrong");
    const tax = edit(invoice, EMPTY, { type: "field", name: "tax", text: "50" });
    expect(look("total", tax)).toBe("read");
    expect(look("line_items.0.amount", tax)).toBe("wrong");
    const other = edit(invoice, EMPTY, { type: "line", index: 1, name: "amount", text: "8" });
    expect(look("line_items.0.amount", other)).toBe("wrong");
  });

  it("is red for a tax that contradicts its rate, until one of the two sides has changed", () => {
    const taxed = anInvoice({
      ...invoice,
      issues: [issue("tax_mismatch", "tax"), issue("low_tax", "tax", "warning")],
    });
    expect(lookOf(taxed, EMPTY, "tax")).toBe("wrong");
    const low = { ...taxed, issues: taxed.issues.slice(1) };
    expect(lookOf(low, EMPTY, "tax")).toBe("look");
    const subtotal = edit(taxed, EMPTY, { type: "field", name: "subtotal", text: "50" });
    const line = edit(taxed, EMPTY, { type: "line", index: 1, name: "tax_rate", text: "0" });
    const customer = edit(taxed, EMPTY, { type: "field", name: "customer_name", text: "B" });
    for (const problem of taxed.issues) {
      expect(isOutdated(taxed, subtotal, problem)).toBe(true);
      expect(isOutdated(taxed, line, problem)).toBe(true);
      expect(isOutdated(taxed, customer, problem)).toBe(false);
    }
  });

  it("asks who sent an invoice from a company to itself, until either name has changed", () => {
    const own = anInvoice({ issues: [issue("same_company", "customer_name", "warning")] });
    expect(lookOf(own, EMPTY, "customer_name")).toBe("look");
    const supplier = edit(own, EMPTY, { type: "field", name: "supplier_name", text: "B" });
    const customer = edit(own, EMPTY, { type: "field", name: "customer_name", text: "B" });
    const total = edit(own, EMPTY, { type: "field", name: "total", text: "5" });
    const [problem] = own.issues;
    expect(problem && isOutdated(own, supplier, problem)).toBe(true);
    expect(problem && isOutdated(own, customer, problem)).toBe(true);
    expect(problem && isOutdated(own, total, problem)).toBe(false);
  });

  it("asks what a document is that doesn't look like an invoice, until somebody has said it", () => {
    const like = issue("not_an_invoice", "document_type", "warning");
    const quote = anInvoice({ issues: [like] });
    expect(lookOf(quote, EMPTY, "document_type")).toBe("look");
    expect(lookOf(anInvoice(), EMPTY, "document_type")).toBe("read");
    const chosen = edit(quote, EMPTY, { type: "kind", value: "receipt" });
    const confirmed = edit(quote, EMPTY, { type: "confirm kind" });
    for (const draft of [chosen, confirmed]) {
      expect(lookOf(quote, draft, "document_type")).toBe("person");
      expect(isOutdated(quote, draft, like)).toBe(true);
    }
    const total = edit(quote, EMPTY, { type: "field", name: "total", text: "5" });
    expect(isOutdated(quote, total, like)).toBe(false);
  });

  it("stays quiet about something optional that isn't there", () => {
    expect(look("discount")).toBe("empty");
    expect(look("tax")).toBe("empty");
  });
});

describe("lines that were hard to read", () => {
  const blurred = anInvoice({
    line_items: [
      aLine({ description: "Paper", amount: "10.00" }),
      aLine({ description: "Penc1ls", amount: "5.00", status: { description: "uncertain" } }),
      aLine({
        description: "Erasers",
        quantity: "2",
        amount: "4.00",
        status: { description: "uncertain", quantity: "invalid", amount: "corrected" },
      }),
    ],
    issues: [anIssue({ code: "uncertain_value", field: "line_items.1.description" })],
  });
  const looks = (draft = EMPTY) =>
    ["1.description", "1.amount", "2.description", "2.quantity", "2.amount"].map((cell) =>
      lookOf(blurred, draft, `line_items.${cell}`),
    );
  const drafted = (...steps: Parameters<typeof edit>[2][]) =>
    steps.reduce((draft, step) => edit(blurred, draft, step), EMPTY);
  const [problem] = blurred.issues as [Issue];

  it("are highlighted where they are unclear, and blue where a person wrote", () => {
    expect(looks()).toEqual(["look", "read", "look", "look", "person"]);
    expect(lookOf(blurred, EMPTY, "line_items.0")).toBe("read");
    expect(lookOf(blurred, EMPTY, "line_items.2")).toBe("look");
    expect(unclearLines(blurred, EMPTY)).toEqual([1, 2]);
  });

  it("are also those with a value that was withheld, because it is not printed there", () => {
    const withheld = anInvoice({
      line_items: [
        aLine({ description: "Paper", amount: null, status: { amount: "rejected" } }),
        aLine({ description: "Pens", amount: null }),
      ],
    });
    expect(lookOf(withheld, EMPTY, "line_items.0.amount")).toBe("look");
    expect(lookOf(withheld, EMPTY, "line_items.1.amount")).toBe("read");
    expect(unclearLines(withheld, EMPTY)).toEqual([0]);
    const typed = edit(withheld, EMPTY, { type: "line", index: 0, name: "amount", text: "9.00" });
    expect(unclearLines(withheld, typed)).toEqual([]);
  });

  it("leave the other values in doubt when one is corrected", () => {
    const draft = drafted({ type: "line", index: 1, name: "description", text: "Pencils" });
    expect(looks(draft)).toEqual(["person", "read", "look", "look", "person"]);
    expect(unclearLines(blurred, draft)).toEqual([2]);
    expect(isOutdated(blurred, draft, problem)).toBe(false);
  });

  it("are settled one value at a time or all together", () => {
    const one = drafted({ type: "confirm cell", index: 2, name: "quantity" });
    expect(looks(one)).toEqual(["look", "read", "look", "person", "person"]);
    const first = drafted({ type: "confirm cell", index: 1, name: "description" });
    expect(looks(first)).toEqual(["person", "read", "look", "look", "person"]);
    const all = drafted({ type: "confirm lines" });
    expect(looks(all)).toEqual(["person", "read", "person", "person", "person"]);
    expect(unclearLines(blurred, all)).toEqual([]);
    expect(isOutdated(blurred, all, problem)).toBe(true);
  });

  it("are still known when a line before them was removed", () => {
    const draft = drafted({ type: "remove line", index: 0 });
    expect(unclearLines(blurred, draft)).toEqual([0, 1]);
    expect(lookOf(blurred, draft, "line_items.0.description")).toBe("look");
  });
});

describe("the note under a value", () => {
  it("gives the reason for a doubt", () => {
    expect(noteOn(invoice, "customer_name")).toEqual({ text: "Two names fit." });
  });

  it("quotes what is printed when it can't be read", () => {
    expect(noteOn(invoice, "invoice_date")).toEqual({ text: "Printed as", quote: "3O/O4/26" });
  });

  it("is left out when there is nothing to say", () => {
    expect(noteOn(invoice, "supplier_name")).toBeNull();
  });
});

describe("the marks on the pages", () => {
  it("say where each value was found, in its ink", () => {
    const marks = marksOf(invoice, EMPTY);
    expect(marks.filter((mark) => mark.page === 2)).toEqual([
      {
        name: "subtotal",
        label: "Subtotal",
        look: "read",
        page: 2,
        box: [0.7, 0.5, 0.8, 0.52],
        cell: null,
      },
      {
        name: "line_items.0",
        label: "Line 1",
        look: "wrong",
        page: 2,
        box: [0.1, 0.3, 0.9, 0.32],
        cell: null,
      },
    ]);
    expect(marks.filter((mark) => mark.page === 1).map((mark) => mark.name)).toEqual([
      "supplier_name",
      "customer_name",
      "invoice_date",
      "currency",
      "total",
    ]);
  });

  it("know the cell of a value that stands in a workbook", () => {
    const row = anInvoice({
      fields: { total: aField("9.00", { evidence: { page: 1, quote: "9", cell: "H4" } }) },
    });
    expect(marksOf(row, EMPTY)).toContainEqual({
      name: "total",
      label: "Total",
      look: "read",
      page: 1,
      box: null,
      cell: "H4",
    });
  });

  it("know the empty cell of a value that its column doesn't have", () => {
    const evidence = { page: 1, quote: "", cell: "D7" };
    const row = anInvoice({
      fields: {
        currency: aField(),
        invoice_date: aField(null, { evidence }),
        tax: aField(null, { evidence: { ...evidence, cell: "F7" } }),
      },
      issues: [issue("missing_field", "invoice_date", "warning")],
    });
    const marks = marksOf(row, EMPTY).map(({ name, look, cell }) => ({ name, look, cell }));
    expect(marks).toEqual([
      { name: "invoice_date", look: "look", cell: "D7" },
      { name: "tax", look: "empty", cell: "F7" },
    ]);
  });

  it("leave out a line that was removed", () => {
    const removed = edit(invoice, EMPTY, { type: "remove line", index: 0 });
    const names = marksOf(invoice, removed).map((mark) => mark.name);
    expect(names).toContain("subtotal");
    expect(names).not.toContain("line_items.0");
  });
});

describe("the ink of a problem", () => {
  it("is red only for what contradicts something else", () => {
    expect(inkOf(anIssue({ code: "total_mismatch", severity: "error" }))).toBe("wrong");
    expect(inkOf(anIssue({ code: "line_amount_mismatch", severity: "warning" }))).toBe("wrong");
    expect(inkOf(anIssue({ code: "tax_mismatch", severity: "error" }))).toBe("wrong");
  });

  it("is yellow for what is missing, like the box it belongs in", () => {
    expect(inkOf(anIssue({ code: "missing_field", severity: "error" }))).toBe("look");
    expect(inkOf(anIssue({ code: "uncertain_value", severity: "warning" }))).toBe("look");
  });

  it("is that of the form for what is only worth knowing", () => {
    expect(inkOf(anIssue({ code: "missing_field", severity: "info" }))).toBe("info");
  });
});
