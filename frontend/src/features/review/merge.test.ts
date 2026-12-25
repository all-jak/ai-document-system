import { describe, expect, it } from "vitest";
import type { FieldName, InvoiceDetail, LineItem } from "@/lib/api/types";
import { aField, aLine, anInvoice, anIssue } from "../../../tests/samples";
import { type Draft, type Edit, EMPTY, edit, isChanged, linesOf, toCorrections } from "./draft";
import { afterSaving, carriedOver } from "./merge";

const before = anInvoice({
  fields: {
    invoice_number: aField("INV-7"),
    supplier_name: aField("Acme Ltd", { status: "uncertain" }),
    tax: aField("200.00"),
    total: aField("1300.00"),
  },
  line_items: [
    aLine({ description: "Paper", quantity: "4", amount: "1000.00" }),
    aLine({ description: "Pens", quantity: "2", amount: "40.00", status: { amount: "uncertain" } }),
  ],
});

/** The invoice as it is once somebody has saved something. */
function changed(
  values: Partial<Record<FieldName, string | null>>,
  lines: LineItem[] = before.line_items,
): InvoiceDetail {
  const fields = Object.entries(values).map(([name, value]) => [
    name,
    aField(value, { status: "corrected" }),
  ]);
  return anInvoice({
    ...before,
    version: before.version + 1,
    line_items: lines,
    currency: values.currency ?? "EUR",
    fields: { ...before.fields, ...Object.fromEntries(fields) },
  });
}

function typed(invoice: InvoiceDetail, start: Draft, ...steps: Edit[]): Draft {
  return steps.reduce((draft, step) => edit(invoice, draft, step), start);
}

const field = (name: FieldName, text: string): Edit => ({ type: "field", name, text });
const paper = (name: "quantity" | "amount" | "description", text: string): Edit => ({
  type: "line",
  index: 0,
  name,
  text,
});

/** The invoice that looks like something else, for as long as nobody has said that it is one. */
const inDoubt = (invoice: InvoiceDetail): InvoiceDetail => ({
  ...invoice,
  issues: [anIssue({ code: "not_an_invoice", field: "document_type" })],
});

describe("after saving", () => {
  function save(sent: Draft, now: Draft, after: InvoiceDetail) {
    return afterSaving(now, { draft: sent, rows: toCorrections(before, sent).rows, before, after });
  }

  it("nothing is left of what was sent", () => {
    const sent = typed(
      before,
      EMPTY,
      field("total", "1200"),
      { type: "confirm", name: "supplier_name" },
      { type: "kind", value: "receipt" },
      paper("quantity", "5"),
    );
    const lines = [aLine({ ...before.line_items[0], quantity: "5" }), aLine(before.line_items[1])];
    const after = { ...changed({ total: "1200" }, lines), document_type: "receipt" as const };
    expect(save(sent, sent, after)).toEqual(EMPTY);
  });

  it("what was typed in the meantime is still there, in the same box and in others", () => {
    const sent = typed(before, EMPTY, field("total", "1200"));
    const now = typed(before, sent, field("total", "1250"), field("tax", "250"));
    const left = save(sent, now, changed({ total: "1200" }));
    expect(left.fields).toEqual({ total: "1250", tax: "250" });
  });

  it("so is what was found right in the meantime, as long as there is a doubt about it", () => {
    const sent = typed(before, EMPTY, field("total", "1200"));
    const now = typed(before, sent, { type: "confirm kind" });
    const after = changed({ total: "1200" });
    const left = save(sent, now, inDoubt(after));
    expect(toCorrections(after, left).changes).toEqual({ document_type: "invoice" });
    expect(save(sent, now, after)).toEqual(EMPTY);
    expect(save(now, now, after)).toEqual(EMPTY);
  });

  it("a value counts as saved however it is written", () => {
    const sent = typed(before, EMPTY, field("total", "1200"));
    const now = typed(before, sent, { type: "leave", name: "total" });
    expect(now.fields.total).toBe("1,200.00");
    expect(save(sent, now, changed({ total: "1200" }))).toEqual(EMPTY);
  });

  it("a value that was taken back in the meantime is a change again", () => {
    const sent = typed(before, EMPTY, field("total", "1200"), paper("quantity", "5"));
    const now = typed(
      before,
      sent,
      { type: "undo", name: "total" },
      { type: "undo cell", index: 0, name: "quantity" },
    );
    const lines = [aLine({ ...before.line_items[0], quantity: "5" }), aLine(before.line_items[1])];
    const after = changed({ total: "1200" }, lines);
    const left = save(sent, now, after);
    expect(toCorrections(after, left).changes).toEqual({
      total: "1300.00",
      line_items: [{ was: 0, quantity: "4" }, { was: 1 }],
    });
  });

  it("lines are known by the place that they got", () => {
    const sent = typed(
      before,
      EMPTY,
      { type: "remove line", index: 0 },
      { type: "add line" },
      { type: "add line" },
      { type: "line", index: 2, name: "description", text: "Ink" },
    );
    const now = typed(
      before,
      sent,
      { type: "line", index: 2, name: "amount", text: "9" },
      { type: "line", index: 1, name: "description", text: "Card" },
    );
    // The line that was still empty was not sent, so the ink is the second one now.
    const after = changed({}, [aLine(before.line_items[1]), aLine({ description: "Ink" })]);
    const left = save(sent, now, after);
    expect(linesOf(after, left).map(({ from, typed }) => ({ from, typed }))).toEqual([
      { from: 0, typed: {} },
      { from: null, typed: { description: "Card" } },
      { from: 1, typed: { amount: "9" } },
    ]);
  });

  it("a line that was removed in the meantime stays removed", () => {
    const sent = typed(before, EMPTY, field("total", "1200"));
    const now = typed(before, sent, { type: "remove line", index: 1 });
    const after = changed({ total: "1200" });
    expect(toCorrections(after, save(sent, now, after)).changes).toEqual({
      line_items: [{ was: 0 }],
    });
  });

  it("what was found right in the meantime still has to be sent", () => {
    const sent = typed(before, EMPTY, { type: "remove line", index: 0 });
    const now = typed(
      before,
      sent,
      { type: "confirm", name: "supplier_name" },
      { type: "confirm cell", index: 0, name: "amount" },
    );
    const after = changed({}, [aLine(before.line_items[1])]);
    expect(toCorrections(after, save(sent, now, after)).changes).toEqual({
      supplier_name: "Acme Ltd",
      line_items: [{ was: 0, amount: "40.00" }],
    });
  });
});

describe("when somebody else has saved something", () => {
  const problemsOf = (after: InvoiceDetail, draft: Draft) => toCorrections(after, draft).problems;

  it("their values are shown, and what was typed elsewhere stays", () => {
    const mine = typed(before, EMPTY, field("total", "1200"), paper("quantity", "5"));
    const lines = [
      aLine({ ...before.line_items[0], amount: "1100.00" }),
      aLine(before.line_items[1]),
    ];
    const after = changed({ tax: "250.00" }, lines);
    const now = carriedOver(mine, before, after);
    const { changes, problems } = toCorrections(after, now);
    expect(changes).toEqual({
      total: "1200",
      line_items: [{ was: 0, quantity: "5" }, { was: 1 }],
    });
    expect(problems).toEqual({});
  });

  it("nothing is left to do where both entered the same", () => {
    const mine = typed(before, EMPTY, field("total", "1200"), paper("quantity", "5"), {
      type: "kind",
      value: "receipt",
    });
    const lines = [
      aLine({ ...before.line_items[0], quantity: "5.0" }),
      aLine(before.line_items[1]),
    ];
    const after = { ...changed({ total: "1200.00" }, lines), document_type: "receipt" as const };
    expect(isChanged(carriedOver(mine, before, after))).toBe(false);
  });

  it("two different values are not decided by who saves last", () => {
    const mine = typed(before, EMPTY, field("total", "1200"));
    const after = changed({ total: "1250.00" });
    const now = carriedOver(mine, before, after);
    expect(toCorrections(after, now).changes).toEqual({});
    const { total } = problemsOf(after, now);
    expect(total?.problem).toBe("Somebody else changed this to 1,250.00.");
    expect(total?.choices?.map(({ text }) => text)).toEqual(["Use theirs", "Keep mine"]);
    const [theirs, own] = total?.choices ?? [];
    expect(theirs && isChanged(edit(after, now, theirs.step))).toBe(false);
    const kept = own && toCorrections(after, edit(after, now, own.step));
    expect(kept?.changes).toEqual({ total: "1200" });
    expect(kept?.problems).toEqual({});
  });

  it("the question stays until it is answered, whatever is typed or saved after it", () => {
    const mine = typed(before, EMPTY, field("total", "1200"));
    const after = changed({ total: "1250.00" });
    const now = typed(after, carriedOver(mine, before, after), field("total", "1210"));
    expect(problemsOf(after, now)).toHaveProperty("total");
    const later = { ...after, version: 3 };
    expect(problemsOf(later, carriedOver(now, after, later))).toHaveProperty("total");
    const undone = edit(after, now, { type: "undo", name: "total" });
    expect(problemsOf(after, edit(after, undone, field("total", "1220")))).toEqual({});
  });

  it("says so when they emptied the box", () => {
    const mine = typed(before, EMPTY, field("tax", "210"));
    const after = changed({ tax: null });
    expect(problemsOf(after, carriedOver(mine, before, after)).tax?.problem).toBe(
      "Somebody else removed this value.",
    );
  });

  it("a value that is another one now has to be looked at again", () => {
    const mine = typed(
      before,
      EMPTY,
      { type: "confirm", name: "supplier_name" },
      { type: "confirm cell", index: 1, name: "amount" },
    );
    expect(carriedOver(mine, before, changed({ tax: "1.00" })).confirmed).toHaveLength(2);
    const lines = [aLine(before.line_items[0]), aLine({ ...before.line_items[1], amount: "44" })];
    const after = changed({ supplier_name: "Apex Ltd" }, lines);
    expect(carriedOver(mine, before, after)).toEqual(EMPTY);
  });

  it("so does the sort of document that somebody found right", () => {
    const mine = typed(inDoubt(before), EMPTY, { type: "confirm kind" });
    const after = changed({ tax: "1.00" });
    expect(carriedOver(mine, inDoubt(before), inDoubt(after))).toEqual(mine);
    expect(carriedOver(mine, inDoubt(before), after)).toEqual(EMPTY);
    const other = { ...after, document_type: "receipt" as const };
    expect(carriedOver(mine, inDoubt(before), other)).toEqual(EMPTY);
  });

  it("the sort of document is asked about like a value", () => {
    const mine = typed(before, EMPTY, { type: "kind", value: "receipt" });
    const after = { ...changed({}), document_type: "credit_note" as const };
    const now = carriedOver(mine, before, after);
    const problem = problemsOf(after, now).document_type;
    expect(problem?.problem).toBe("Somebody else changed this to Credit note.");
    const [theirs, own] = problem?.choices ?? [];
    expect(theirs && isChanged(edit(after, now, theirs.step))).toBe(false);
    expect(own && toCorrections(after, edit(after, now, own.step)).changes).toEqual({
      document_type: "receipt",
    });
  });

  it("a value of a line is asked about on its own", () => {
    const mine = typed(before, EMPTY, paper("quantity", "5"), paper("amount", "1250"));
    const lines = [aLine({ ...before.line_items[0], quantity: "6" }), aLine(before.line_items[1])];
    const after = changed({}, lines);
    const now = carriedOver(mine, before, after);
    expect(Object.keys(problemsOf(after, now))).toEqual(["line_items.0.quantity"]);
    const [theirs, own] = problemsOf(after, now)["line_items.0.quantity"]?.choices ?? [];
    expect(theirs && toCorrections(after, edit(after, now, theirs.step)).changes).toEqual({
      line_items: [{ was: 0, amount: "1250" }, { was: 1 }],
    });
    expect(own && toCorrections(after, edit(after, now, own.step)).changes).toEqual({
      line_items: [{ was: 0, quantity: "5", amount: "1250" }, { was: 1 }],
    });
  });

  it("the lines are asked about as a whole when there are others now", () => {
    const mine = typed(before, EMPTY, paper("quantity", "5"), { type: "remove line", index: 1 });
    const theirs = [
      aLine({ description: "Paper, A4", quantity: "4", amount: "1000.00" }),
      aLine(before.line_items[1]),
      aLine({ description: "Ink", amount: "9.00" }),
    ];
    const after = changed({}, theirs);
    const now = carriedOver(mine, before, after);
    const { line_items: problem } = problemsOf(after, now);
    expect(problem?.problem).toBe("Somebody else changed the line items. There are 3 now.");
    const [use, own] = problem?.choices ?? [];
    expect(use && isChanged(edit(after, now, use.step))).toBe(false);
    // None of their lines is the one that was corrected, so it is sent in full.
    expect(own && toCorrections(after, edit(after, now, own.step)).changes).toEqual({
      line_items: [{ description: "Paper", quantity: "5", amount: "1000.00" }],
    });
  });

  it("a correction doesn't end up on another line that took the place", () => {
    const mine = typed(before, EMPTY, paper("quantity", "5"));
    const others = [aLine({ description: "Card", quantity: "4", amount: "80.00" })];
    const after = changed({}, [...others, aLine(before.line_items[1])]);
    const now = carriedOver(mine, before, after);
    const [, own] = problemsOf(after, now).line_items?.choices ?? [];
    // The pens are the line that they were, only the paper is not among the lines any more.
    expect(own && toCorrections(after, edit(after, now, own.step)).changes).toEqual({
      line_items: [{ description: "Paper", quantity: "5", amount: "1000.00" }, { was: 1 }],
    });
  });

  it("an amount means the same although they chose another currency", () => {
    const mine = typed(before, EMPTY, field("total", "1200.50"));
    const after = changed({ currency: "KWD" });
    const now = carriedOver(mine, before, after);
    expect(now.fields.total).toBe("1,200.500");
  });
});
