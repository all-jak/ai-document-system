import { describe, expect, it } from "vitest";
import { aField, aLine, anInvoice, anIssue } from "../../../tests/samples";
import { EMPTY, edit } from "./draft";
import { nextToCheck } from "./next";

describe("the next box to check", () => {
  const flagged = anInvoice({
    fields: { supplier_name: aField("Acme Ltd", { status: "uncertain" }) },
    line_items: [aLine({ amount: "9.00" })],
    issues: [
      { code: "total_mismatch", severity: "error", field: "total", message: "" },
      { code: "uncertain_value", severity: "warning", field: "supplier_name", message: "" },
      { code: "missing_field", severity: "info", field: "subtotal", message: "" },
      {
        code: "line_amount_mismatch",
        severity: "error",
        field: "line_items.0.amount",
        message: "",
      },
    ].map((issue, index) => ({
      id: String(index),
      expected: null,
      actual: null,
      ...issue,
    })) as never,
  });

  it("goes through the form from top to bottom, whatever order the problems have", () => {
    expect(nextToCheck(flagged, EMPTY, null)).toBe("supplier_name");
    expect(nextToCheck(flagged, EMPTY, "supplier_name")).toBe("line_items.0.amount");
    expect(nextToCheck(flagged, EMPTY, "line_items.0.amount")).toBe("total");
    expect(nextToCheck(flagged, EMPTY, "total")).toBeNull();
  });

  it("comes to the type where it stands on the form", () => {
    const quote = anInvoice({
      issues: [
        anIssue({ code: "missing_field", field: "currency" }),
        anIssue({ code: "not_an_invoice", field: "document_type" }),
        anIssue({ code: "missing_field", field: "invoice_date" }),
      ],
    });
    expect(nextToCheck(quote, EMPTY, "invoice_number")).toBe("invoice_date");
    expect(nextToCheck(quote, EMPTY, "invoice_date")).toBe("document_type");
    expect(nextToCheck(quote, EMPTY, "document_type")).toBe("currency");
  });

  it("passes over what is already confirmed or corrected", () => {
    const draft = edit(flagged, EMPTY, { type: "confirm", name: "supplier_name" });
    expect(nextToCheck(flagged, draft, null)).toBe("line_items.0.amount");
  });

  it("goes through all the unclear values of the lines, not only the one with the message", () => {
    const status = { description: "uncertain" } as const;
    const blurred = anInvoice({
      fields: { total: aField("9.00") },
      line_items: [
        aLine({ description: "Paper", status }),
        aLine({ description: "Card" }),
        aLine({ description: "Pens", amount: "9.00", status: { ...status, amount: "uncertain" } }),
      ],
      issues: [
        anIssue({ field: "line_items.0.description" }),
        anIssue({ code: "total_mismatch", field: "total" }),
      ],
    });
    const order = ["line_items.0.description", "line_items.2.description", "line_items.2.amount"];
    let at: string | null = null;
    for (const name of [...order, "total", null]) {
      at = nextToCheck(blurred, EMPTY, at);
      expect(at).toBe(name);
    }
    const settled = edit(blurred, EMPTY, { type: "confirm lines" });
    expect(nextToCheck(blurred, settled, null)).toBe("total");
  });

  it("knows where a line is now that one before it was removed", () => {
    const wrong = anInvoice({
      line_items: [aLine({ amount: "1.00" }), aLine({ amount: "2.00" })],
      issues: [
        anIssue({ code: "line_amount_missing", field: "line_items.0.amount" }),
        anIssue({ code: "line_amount_mismatch", field: "line_items.1.amount" }),
      ],
    });
    const removed = edit(wrong, EMPTY, { type: "remove line", index: 0 });
    expect(nextToCheck(wrong, removed, null)).toBe("line_items.0.amount");
    expect(nextToCheck(wrong, removed, "line_items.0.amount")).toBeNull();
  });
});
