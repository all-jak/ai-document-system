import { describe, expect, it } from "vitest";
import { aField, aLine, anInvoice } from "../../../tests/samples";
import {
  type Draft,
  type Edit,
  EMPTY,
  edit,
  isChanged,
  toCorrections as prepared,
  removedLines,
} from "./draft";

const invoice = anInvoice({
  fields: {
    invoice_number: aField("INV-7"),
    invoice_date: aField("2026-04-03"),
    supplier_name: aField("Acme Ltd", { status: "uncertain", note: "Two names fit." }),
    subtotal: aField("1000.00"),
    tax: aField("200.00"),
    total: aField("1250.00"),
  },
  line_items: [
    aLine({ description: "Paper", quantity: "10", unit_price: "100.00", amount: "1000.00" }),
  ],
});

function toCorrections(...from: Parameters<typeof prepared>) {
  const { changes, problems } = prepared(...from);
  return { changes, problems };
}

function edited(...steps: Parameters<typeof edit>[2][]): Draft {
  return steps.reduce((draft, step) => edit(invoice, draft, step), EMPTY);
}

describe("a draft", () => {
  it("starts unchanged", () => {
    expect(isChanged(EMPTY)).toBe(false);
    expect(toCorrections(invoice, EMPTY)).toEqual({ changes: {}, problems: {} });
  });

  it("sends only what was changed", () => {
    const draft = edited({ type: "field", name: "total", text: "1,200.00" });
    expect(toCorrections(invoice, draft)).toEqual({ changes: { total: "1200.00" }, problems: {} });
  });

  it("is unchanged again when the first text is typed back", () => {
    const draft = edited(
      { type: "field", name: "total", text: "1,200.00" },
      { type: "field", name: "total", text: "1,250.00" },
    );
    expect(isChanged(draft)).toBe(false);
  });

  it("tidies a value on leaving the box, and drops it if it means the same", () => {
    const typed = edited({ type: "field", name: "total", text: "1200" });
    expect(edit(invoice, typed, { type: "leave", name: "total" }).fields.total).toBe("1,200.00");
    const same = edited({ type: "field", name: "total", text: "1250" });
    expect(isChanged(edit(invoice, same, { type: "leave", name: "total" }))).toBe(false);
  });

  it("empties a value with null", () => {
    const draft = edited({ type: "field", name: "tax", text: "" });
    expect(toCorrections(invoice, draft).changes).toEqual({ tax: null });
  });

  it("confirms an uncertain value by sending it as it is", () => {
    const draft = edited({ type: "confirm", name: "supplier_name" });
    expect(isChanged(draft)).toBe(true);
    expect(toCorrections(invoice, draft).changes).toEqual({ supplier_name: "Acme Ltd" });
  });

  it("holds back what it can't read, with the reason", () => {
    const draft = edited({ type: "field", name: "total", text: "twelve" });
    expect(toCorrections(invoice, draft)).toEqual({
      changes: {},
      problems: { total: { problem: "Type an amount such as 1,234.50." } },
    });
  });

  it("sends of the lines what was changed, and otherwise only which line it is", () => {
    const three = { ...invoice, line_items: ["A", "B", "C"].map((x) => aLine({ description: x })) };
    const draft = [
      { type: "remove line", index: 0 } as const,
      { type: "line", index: 1, name: "amount", text: "1.000,50" } as const,
      { type: "line", index: 1, name: "description", text: "" } as const,
      { type: "add line" } as const,
      { type: "line", index: 2, name: "description", text: "Delivery" } as const,
    ].reduce((now, step) => edit(three, now, step), EMPTY);
    expect(toCorrections(three, draft).changes).toEqual({
      line_items: [
        { was: 1 },
        { was: 2, amount: "1000.50", description: null },
        { description: "Delivery" },
      ],
    });
  });

  it("confirms unclear values of a line by sending them as they are", () => {
    const status = { description: "uncertain", amount: "uncertain" } as const;
    const line = aLine({ description: "Paper", quantity: "10", amount: "1000.00", status });
    const blurred = { ...invoice, line_items: [line, aLine({ description: "Pens" })] };
    const one = edit(blurred, EMPTY, { type: "confirm cell", index: 0, name: "amount" });
    expect(isChanged(one)).toBe(true);
    expect(toCorrections(blurred, one).changes).toEqual({
      line_items: [{ was: 0, amount: "1000.00" }, { was: 1 }],
    });
    const all = edit(blurred, one, { type: "confirm lines" });
    expect(toCorrections(blurred, all).changes).toEqual({
      line_items: [{ was: 0, description: "Paper", amount: "1000.00" }, { was: 1 }],
    });
    const retyped = edit(blurred, all, { type: "line", index: 0, name: "amount", text: "9" });
    expect(toCorrections(blurred, retyped).changes).toEqual({
      line_items: [{ was: 0, description: "Paper", amount: "9" }, { was: 1 }],
    });
    const back = edit(blurred, one, { type: "line", index: 0, name: "amount", text: "1,000" });
    expect(isChanged(edit(blurred, back, { type: "leave line", index: 0, name: "amount" }))).toBe(
      false,
    );
  });

  it("confirms that a value is really missing by sending that there is none", () => {
    const line = aLine({ description: "Paper", status: { quantity: "uncertain" } });
    const lost = { ...invoice, line_items: [line] };
    const draft = edit(lost, EMPTY, { type: "confirm lines" });
    expect(isChanged(draft)).toBe(true);
    expect(toCorrections(lost, draft).changes).toEqual({
      line_items: [{ was: 0, quantity: null }],
    });
  });

  it("adds and removes lines, and ignores one left empty", () => {
    const added = edited(
      { type: "add line" },
      { type: "line", index: 1, name: "description", text: "Delivery" },
      { type: "add line" },
    );
    expect(toCorrections(invoice, added).changes.line_items).toHaveLength(2);
    const removed = edited({ type: "remove line", index: 0 });
    expect(toCorrections(invoice, removed).changes).toEqual({ line_items: [] });
  });

  it("brings removed lines back to where they were, beside those that were added", () => {
    const four = anInvoice({ line_items: ["a", "b", "c", "d"].map((amount) => aLine({ amount })) });
    const steps: Edit[] = [
      { type: "add line" },
      { type: "remove line", index: 0 },
      { type: "remove line", index: 1 },
    ];
    const removed = steps.reduce((draft, step) => edit(four, draft, step), EMPTY);
    expect(removedLines(four, removed)).toEqual([0, 2]);
    const restored = edit(four, removed, { type: "restore lines" });
    expect(restored.lines?.map(({ key }) => key)).toEqual([
      "was 0",
      "was 1",
      "was 2",
      "was 3",
      "new 1",
    ]);
    expect(removedLines(four, restored)).toEqual([]);

    const all = [0, 0, 0, 0].reduce(
      (draft, index) => edit(four, draft, { type: "remove line", index }),
      EMPTY,
    );
    expect(isChanged(edit(four, all, { type: "restore lines" }))).toBe(false);
  });

  it("names the cell that can't be read", () => {
    const draft = edited({ type: "line", index: 0, name: "quantity", text: "ten" });
    expect(toCorrections(invoice, draft).problems).toEqual({
      "line_items.0.quantity": { problem: "Type a number." },
    });
  });

  it("offers both readings of a date and of a number, and takes the one that is chosen", () => {
    let draft = edited(
      { type: "field", name: "invoice_date", text: "05/06/2026" },
      { type: "line", index: 0, name: "quantity", text: "1.500" },
    );
    const { changes, problems } = toCorrections(invoice, draft);
    expect(changes).toEqual({});
    expect(problems.invoice_date?.choices?.map(({ text }) => text)).toEqual([
      "5 Jun 2026",
      "6 May 2026",
    ]);
    const amounts = problems["line_items.0.quantity"]?.choices ?? [];
    expect(amounts.map(({ text }) => text)).toEqual(["1500", "1.5"]);
    for (const choice of [problems.invoice_date?.choices?.[1], amounts[1]]) {
      if (choice) draft = edit(invoice, draft, choice.step);
    }
    expect(toCorrections(invoice, draft)).toEqual({
      changes: { invoice_date: "2026-05-06", line_items: [{ was: 0, quantity: "1.5" }] },
      problems: {},
    });
  });

  it("doesn't touch a value of a line that somebody only passes through", () => {
    const line = aLine({ quantity: "1.234", unit_price: "12.500", amount: "15.425" });
    const kuwaiti = anInvoice({ fields: { currency: aField("KWD") }, line_items: [line, line] });
    let draft = edit(kuwaiti, EMPTY, { type: "line", index: 1, name: "amount", text: "15.4" });
    const before = draft;
    for (const name of ["quantity", "unit_price", "amount"] as const) {
      draft = edit(kuwaiti, draft, { type: "leave line", index: 0, name });
    }
    expect(draft).toEqual(before);
    expect(toCorrections(kuwaiti, draft).changes).toEqual({
      line_items: [{ was: 0 }, { was: 1, amount: "15.4" }],
    });
  });

  it("reads amounts in the currency that was chosen, not in the one that was wrong", () => {
    const draft = edited(
      { type: "field", name: "currency", text: "KWD" },
      { type: "field", name: "total", text: "12.500" },
      { type: "leave", name: "total" },
    );
    expect(draft.fields.total).toBe("12.500");
    expect(toCorrections(invoice, draft).changes).toEqual({ currency: "KWD", total: "12.500" });
  });

  it("keeps what an amount means when another currency is chosen after it", () => {
    const fields = { ...invoice.fields, currency: aField("KWD") };
    const kuwaiti = { ...invoice, currency: "KWD", fields };
    let draft = edit(kuwaiti, EMPTY, { type: "field", name: "total", text: "12.500" });
    draft = edit(kuwaiti, draft, { type: "line", index: 0, name: "amount", text: "9.125" });
    draft = edit(kuwaiti, draft, { type: "field", name: "currency", text: "EUR" });
    expect(draft.fields.total).toBe("12.50");
    expect(toCorrections(kuwaiti, draft).changes).toEqual({
      currency: "EUR",
      total: "12.50",
      line_items: [{ was: 0, amount: "9.1250" }],
    });
  });

  it("is unchanged again when a line gets its first text back", () => {
    const draft = edited(
      { type: "line", index: 0, name: "description", text: "Card" },
      { type: "line", index: 0, name: "description", text: "Paper" },
    );
    expect(isChanged(draft)).toBe(false);
  });

  it("changes the kind of document", () => {
    const draft = edited({ type: "kind", value: "receipt" });
    expect(toCorrections(invoice, draft).changes).toEqual({ document_type: "receipt" });
    expect(isChanged(edit(invoice, draft, { type: "kind", value: "invoice" }))).toBe(false);
  });

  it("sends the kind of document as it is when somebody has found it right", () => {
    const draft = edited({ type: "confirm kind" });
    expect(isChanged(draft)).toBe(true);
    expect(toCorrections(invoice, draft).changes).toEqual({ document_type: "invoice" });
  });

  it("forgets everything when discarded", () => {
    const draft = edited({ type: "field", name: "total", text: "1" });
    expect(edit(invoice, draft, { type: "discard" })).toBe(EMPTY);
  });
});
