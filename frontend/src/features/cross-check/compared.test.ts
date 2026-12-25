import { describe, expect, it } from "vitest";
import { aField, aLine, anInvoice, aPair, aSide } from "../../../tests/samples";
import {
  agreement,
  apart,
  changedTo,
  equalIn,
  gapOf,
  labelFor,
  marksOn,
  placesOf,
  rowsOf,
  saidBy,
  shownIn,
  sideName,
  totalsOf,
  verdict,
  written,
} from "./compared";

describe("apart", () => {
  it("finds the part between a common start and a common end", () => {
    expect(apart("14,325.50", "14,338.00")).toEqual([
      ["14,3", "25.5", "0"],
      ["14,3", "38.0", "0"],
    ]);
  });

  it("doesn't use a character twice", () => {
    expect(apart("11", "111")).toEqual([
      ["11", "", ""],
      ["11", "1", ""],
    ]);
  });

  it("takes everything when nothing is the same", () => {
    expect(apart("Paper", "Toner")).toEqual([
      ["", "Pap", "er"],
      ["", "Ton", "er"],
    ]);
    expect(apart("EUR", "GBP")).toEqual([
      ["", "EUR", ""],
      ["", "GBP", ""],
    ]);
  });
});

describe("what a difference is about", () => {
  it.each([
    ["total", "Total"],
    ["invoice_date", "Invoice date"],
    ["line_items.2.unit_price", "Line 3, unit price"],
    ["line_items.0", "Line 1"],
    ["line_items.right.3", "Line 4"],
    ["line_items", "Line items"],
    ["net_amount", "Net amount"],
  ])("%s is called %s", (field, label) => {
    expect(labelFor(field)).toBe(label);
  });

  it.each([
    ["total", undefined, ["total", "total"]],
    ["line_items.2.amount", undefined, ["line_items.2", "line_items.2"]],
    ["line_items.2.amount", "line_items.0.amount", ["line_items.2", "line_items.0"]],
    ["line_items.1", undefined, ["line_items.1", null]],
    ["line_items.right.0", undefined, [null, "line_items.0"]],
    ["net_amount", undefined, ["subtotal", "subtotal"]],
  ])("%s with %s on the right is at %j", (field, right_field, places) => {
    expect(placesOf({ field, right_field })).toEqual(places);
  });

  it.each([
    ["total", "1234.5", "JPY", "1,234.5"],
    ["total", "1234.5", "EUR", "1,234.50"],
    ["net_amount", "1234.5", "EUR", "1,234.50"],
    ["line_items.0.unit_price", "0.125", "EUR", "0.125"],
    ["line_items.0.quantity", "2", "EUR", "2"],
    ["invoice_date", "2026-04-03", "EUR", "3 Apr 2026"],
    ["supplier_name", "Acme Ltd", null, "Acme Ltd"],
  ])("%s %s in %s is written %s", (field, value, currency, text) => {
    expect(written(field, value, currency)).toBe(text);
  });

  it.each([
    ["total", "12.5", "EUR", "+12.50"],
    ["total", "-9", "EUR", "−9.00"],
    ["line_items.0.quantity", "2", "EUR", "+2"],
    ["line_items.0.quantity", "-1.5", null, "−1.5"],
  ])("a %s that is %s away in %s is written %s", (field, delta, currency, text) => {
    expect(gapOf(field, delta, currency)).toBe(text);
  });
});

describe("saidBy", () => {
  const about = (field: string, left: string | null, right: string | null) =>
    saidBy({ field, left, right }, ["EUR", "JPY"]);

  it("splits both values where they differ, each in its own currency", () => {
    expect(about("total", "1200.5", "1300")).toEqual([
      ["1,", "200.5", "0"],
      ["1,", "30", "0"],
    ]);
  });

  it("has nothing for the side without the line", () => {
    expect(about("line_items.1", "Paper", null)).toEqual([["Paper", "", ""], null]);
    expect(about("line_items.right.1", null, "Toner")).toEqual([null, ["Toner", "", ""]]);
  });

  it("has nothing where there is no value", () => {
    expect(about("total", "1200.5", null)).toEqual([["1,200.50", "", ""], null]);
    expect(about("total", null, null)).toEqual([null, null]);
  });

  it("tells a line without a description from one that isn't there", () => {
    expect(about("line_items.1", null, null)).toEqual([["No description", "", ""], null]);
  });
});

describe("changedTo", () => {
  const invoice = anInvoice({
    currency: "EUR",
    fields: { total: aField("1200.5"), supplier_name: aField("Acme Ltd"), tax: aField(null) },
  });
  it.each([
    ["total", "1200.50", null],
    ["total", "1300.00", "1,200.50"],
    ["total", null, "1,200.50"],
    ["supplier_name", "Acme Ltd", null],
    ["supplier_name", "Acne Ltd", "Acme Ltd"],
    ["tax", "3.00", "empty"],
    ["tax", null, null],
    ["line_items.0.amount", "3.00", null],
  ])("%s was %s, so it says %s", (field, then, now) => {
    expect(changedTo(invoice, field, then)).toBe(now);
  });

  it("knows that the amounts of a credit note were compared as negative ones", () => {
    const fields = { total: aField("120.00"), tax: aField("-20.00") };
    const credit = anInvoice({ document_type: "credit_note", currency: "EUR", fields });
    expect(changedTo(credit, "total", "-120.00")).toBeNull();
    expect(changedTo(credit, "tax", "-20.00")).toBeNull();
    expect(changedTo(credit, "total", "-90.00")).toBe("−120.00");
    // It was an invoice then.
    expect(changedTo(credit, "total", "120.00")).toBe("−120.00");
  });

  it("knows nothing before the invoice is there", () => {
    expect(changedTo(undefined, "total", "3.00")).toBeNull();
  });
});

describe("the rows of a pair", () => {
  const tax = { field: "tax", left: "1.00", right: "2.00", delta: "1.00", right_field: null };
  const line = { ...tax, field: "line_items.0.amount" };

  it("are what differs", () => {
    expect(rowsOf(aPair({ status: "mismatched", differences: [tax, line] }))).toEqual([tax, line]);
  });

  it("are the totals when nothing does, or when there is only one side", () => {
    const total = { field: "total", delta: null, right_field: null };
    expect(rowsOf(aPair())).toEqual([{ ...total, left: "1200.00", right: "1200.00" }]);
    expect(rowsOf(aPair({ status: "right_only", left: null, right: aSide() }))).toEqual([
      { ...total, left: null, right: "1200.00" },
    ]);
  });

  it("leave out what is equal, which is listed for itself", () => {
    const pair = aPair({
      status: "mismatched",
      differences: [tax],
      not_compared: ["customer_name", "line_items"],
    });
    const fields = ["invoice_number", "invoice_date", "supplier_name", "currency"];
    expect(equalIn(pair)).toEqual({ fields: [...fields, "subtotal", "total"], lines: false });
    expect(equalIn({ ...pair, differences: [line], not_compared: [] }).lines).toBe(false);
    expect(equalIn({ ...pair, not_compared: ["customer_name"] }).lines).toBe(true);
    const net = { ...tax, field: "net_amount" };
    expect(equalIn({ ...pair, differences: [net] }).fields).not.toContain("subtotal");
    expect(equalIn(aPair({ status: "left_only", right: null }))).toEqual({
      fields: [],
      lines: false,
    });
  });
});

describe("verdict", () => {
  const none = { matched: 0, mismatched: 0, left_only: 0, right_only: 0 };
  it.each([
    [{ matched: 12 }, "All 12 invoices are equal on both sides."],
    [{ matched: 1 }, "The invoice is equal on both sides."],
    [{ matched: 9, mismatched: 3 }, "3 invoices differ. The other 9 are equal."],
    [{ matched: 1, mismatched: 1 }, "1 invoice differs. The other one is equal."],
    [
      { matched: 9, mismatched: 3, left_only: 2, right_only: 1 },
      "3 invoices differ and 3 are only on one side. The other 9 are equal.",
    ],
    [{ matched: 9, left_only: 1 }, "1 invoice is only on one side. The other 9 are equal."],
    [{ mismatched: 2 }, "2 invoices differ. None are equal."],
  ])("%j", (summary, text) => {
    expect(verdict({ ...none, ...summary })).toBe(text);
  });
});

describe("totalsOf", () => {
  it("puts the sums that differ first, with how much is between them", () => {
    const totals = totalsOf({
      left_total: { EUR: "10.00", GBP: "7.00", unknown: "1.00" },
      right_total: { EUR: "10.00", GBP: "9.50", USD: "5.00", unknown: "1.00" },
    });
    expect(totals).toEqual([
      { currency: "GBP", left: "7.00", right: "9.50", delta: "2.5" },
      { currency: "USD", left: null, right: "5.00", delta: "5" },
      { currency: "EUR", left: "10.00", right: "10.00", delta: "0" },
      { currency: null, left: "1.00", right: "1.00", delta: "0" },
    ]);
  });
});

describe("agreement", () => {
  it.each([
    [["EUR"], "The totals in EUR are equal."],
    [["EUR", "GBP", "USD"], "The totals in EUR, GBP and USD are equal."],
    [[null], "The totals without a currency are equal."],
    [["EUR", null], "The totals in EUR and without a currency are equal."],
    [[], null],
  ])("%j", (currencies, text) => {
    const equal = currencies.map((currency) => ({ currency, left: "1", right: "1", delta: "0" }));
    const other = { currency: "CHF", left: "1", right: "3", delta: "2" };
    expect(agreement([other, ...equal])).toBe(text);
  });
});

describe("shownIn", () => {
  const none = { matched: 9, mismatched: 0, left_only: 0, right_only: 0 };
  it.each([
    [null, { mismatched: 2, left_only: 1 }, "mismatched"],
    [null, { right_only: 1 }, "right_only"],
    [null, {}, "all"],
    ["matched", { mismatched: 2 }, "matched"],
    ["all", { mismatched: 2 }, "all"],
    ["left_only", { mismatched: 2 }, "mismatched"],
    ["nonsense", { mismatched: 2 }, "mismatched"],
  ])("asked for %s, with %j", (wanted, summary, shown) => {
    expect(shownIn(wanted, { ...none, ...summary })).toBe(shown);
  });
});

describe("sideName", () => {
  it("names one file and counts the others", () => {
    const file = (filename: string) => ({ id: filename, filename, invoices: 1 });
    expect(sideName([file("a.pdf")])).toBe("a.pdf");
    expect(sideName([file("a.pdf"), file("b.pdf"), file("c.pdf")])).toBe("a.pdf and 2 more");
  });
});

describe("marksOn", () => {
  const box: [number, number, number, number] = [0.1, 0.2, 0.3, 0.25];
  const invoice = anInvoice({
    fields: {
      total: aField("10.00"),
      tax: aField("1.00"),
      currency: aField("EUR", { evidence: null }),
      discount: aField("3.00"),
    },
    line_items: [
      aLine({ description: "Paper", evidence: { page: 2, quote: "Paper", box } }),
      aLine({ description: "Toner", evidence: { page: 2, quote: "Toner", box } }),
    ],
  });

  it("marks what was compared, and in red what differs", () => {
    const marks = marksOn(invoice, ["total", "line_items.1"]);
    expect(marks.map(({ name, look, page }) => [name, look, page])).toEqual([
      ["tax", "read", 1],
      ["total", "wrong", 1],
      ["line_items.1", "wrong", 2],
    ]);
  });
});
