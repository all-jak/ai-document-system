import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { nextInvoiceKey } from "@/lib/api/queries";
import { problem } from "../../../tests/api";
import { api, box, button, clean, flagged, NEXT, open } from "../../../tests/desk";
import { router } from "../../../tests/navigation";
import { aField, aLine, anInvoice, anIssue } from "../../../tests/samples";

vi.mock("next/navigation", () => import("../../../tests/navigation"));
vi.mock("next/link", () => import("../../../tests/link"));

describe("checking an invoice", () => {
  it("starts at the first value that needs a look", async () => {
    open(flagged);
    await waitFor(async () => expect(await box("Supplier")).toHaveFocus());
  });

  it("goes from one doubtful value to the next with Enter, and then to the button", async () => {
    const { user, sent } = open(flagged);
    await waitFor(async () => expect(await box("Supplier")).toHaveFocus());

    await user.keyboard("{Enter}");
    expect(await box("Total")).toHaveFocus();
    expect(screen.getByText("Confirmed")).toBeVisible();

    await user.keyboard("{Enter}");
    expect(button("Save and approve")).toHaveFocus();

    await user.keyboard("{Enter}");
    await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/review/${NEXT}`));
    expect(sent("PATCH")[0]?.body).toEqual({ supplier_name: "Acme Ltd" });
    expect(sent("POST")[0]?.body).toEqual({ decision: "approved" });
  });

  it("sends what was typed as a plain value, and only for the version it was typed into", async () => {
    const { user, sent } = open(flagged);
    const total = await box("Total");
    await user.clear(total);
    await user.type(total, "1.200,00 €");
    await user.click(button("Save"));

    await waitFor(() => expect(sent("PATCH")).toHaveLength(1));
    expect(sent("PATCH")[0]?.body).toEqual({ total: "1200.00" });
    expect(sent("PATCH")[0]?.headers.get("if-match")).toBe('"1"');
    await waitFor(() => expect(screen.queryByRole("button", { name: "Save" })).toBeNull());
    expect(total).toHaveValue("1,200.00");
  });

  it("brings back what was there with Escape", async () => {
    const { user } = open(flagged);
    const total = await box("Total");
    await user.clear(total);
    await user.type(total, "7{Escape}");
    expect(total).toHaveValue("1,300.00");
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("says what can't be read, once it is finished, instead of sending it", async () => {
    const { user, sent } = open(flagged);
    const total = await box("Total");
    await user.clear(total);
    await user.type(total, "twelve");
    expect(screen.queryByText("Type an amount such as 1,234.50.")).toBeNull();

    await user.click(button("Save"));
    expect(screen.getByText("Type an amount such as 1,234.50.")).toBeVisible();
    expect(total).toHaveFocus();
    expect(total).toBeInvalid();
    expect(sent("PATCH")).toHaveLength(0);
  });

  it("asks which day is meant when a date can be read in two ways", async () => {
    const { user } = open(flagged);
    const date = await box("Invoice date");
    await user.clear(date);
    await user.type(date, "03/04/2026{Enter}");
    await user.click(button("4 Mar 2026"));
    expect(date).toHaveValue("4 Mar 2026");
    expect(screen.queryByText("Which day is meant?")).toBeNull();
  });

  it("corrects a line and adds another one", async () => {
    const { user, sent } = open(flagged);
    const quantity = await box("Line 1, quantity");
    await user.clear(quantity);
    await user.type(quantity, "5");
    await user.click(button("Add a line"));
    await waitFor(async () => expect(await box("Line 2, description")).toHaveFocus());
    await user.keyboard("Pens");
    await user.type(await box("Line 2, amount"), "12,5");
    await user.click(button("Save"));

    await waitFor(() => expect(sent("PATCH")).toHaveLength(1));
    expect(sent("PATCH")[0]?.body).toEqual({
      line_items: [
        { was: 0, quantity: "5" },
        { description: "Pens", amount: "12.50" },
      ],
    });
  });

  it("asks which number is meant when a quantity can be read in two ways", async () => {
    const { user, sent } = open(flagged);
    const quantity = await box("Line 1, quantity");
    await user.clear(quantity);
    await user.type(quantity, "1.500");
    expect(screen.queryByText(/Which number is meant/)).toBeNull();
    await user.click(button("Save"));

    expect(quantity).toHaveAccessibleDescription("Line 1, quantity: Which number is meant?");
    expect(sent("PATCH")).toHaveLength(0);
    await user.click(button("1.5"));
    expect(quantity).toHaveValue("1.5");
    expect(quantity).toHaveFocus();
    expect(screen.queryByText(/Which number is meant/)).toBeNull();
    await user.click(button("Save"));
    await waitFor(() => expect(sent("PATCH")).toHaveLength(1));
    expect(sent("PATCH")[0]?.body).toEqual({ line_items: [{ was: 0, quantity: "1.5" }] });
  });

  it("leaves a number alone that somebody only passes through", async () => {
    const lines = [
      aLine({ description: "Dates", quantity: "1.234", unit_price: "12.500", amount: "15.425" }),
    ];
    const fields = { ...flagged.fields, currency: aField("KWD"), total: aField("15.425") };
    const { user, sent } = open({ ...flagged, currency: "KWD", line_items: lines, fields });
    await user.type(await box("Line 1, description"), "!");
    for (const name of ["quantity", "unit price", "amount"]) {
      await user.click(await box(`Line 1, ${name}`));
    }
    await user.click(await box("Total"));
    expect(await box("Line 1, unit price")).toHaveValue("12.500");
    await user.click(button("Save"));
    await waitFor(() => expect(sent("PATCH")).toHaveLength(1));
    expect(sent("PATCH")[0]?.body).toEqual({ line_items: [{ was: 0, description: "Dates!" }] });
  });

  it("shows which sum a total was compared with", async () => {
    open(flagged);
    const totals = within(await screen.findByRole("region", { name: "Totals" }));
    expect(totals.getByText(/1 line comes to/)).toHaveTextContent("1 line comes to 1,000.00");
    expect(totals.getByText(/Subtotal and tax come to/)).toHaveTextContent(
      "Subtotal and tax come to 1,200.00, 100.00 less than this",
    );
  });

  it("adds shipping where the invoice does", async () => {
    const fields = {
      ...clean.fields,
      shipping: aField("10.00"),
      subtotal: aField("1010.00"),
      total: aField("1210.00"),
    };
    open(anInvoice({ ...clean, fields }));
    const totals = within(await screen.findByRole("region", { name: "Totals" }));
    expect(totals.getByText(/^1 line and other charges come to/)).toHaveTextContent(/1,010\.00$/);
    expect(totals.getByText(/^Subtotal and tax come to/)).toHaveTextContent(/1,210\.00$/);
  });

  it("says when prices have the tax in them", async () => {
    const lines = [aLine({ description: "Paper", amount: "1200.00" })];
    open(anInvoice({ ...clean, line_items: lines }));
    const totals = within(await screen.findByRole("region", { name: "Totals" }));
    expect(totals.getByText(/^1 line, tax included,/)).toHaveTextContent(/comes to 1,200\.00$/);
  });
});

describe("the columns of the lines", () => {
  const heads = async () =>
    within(await screen.findByRole("table"))
      .getAllByRole("columnheader")
      .map((head) => head.textContent);
  const usual = ["Description", "Quantity", "Unit price", "Tax %", "Amount", "Remove"];

  it("are the usual ones where nothing else is printed", async () => {
    open(flagged);
    expect(await heads()).toEqual(usual);
  });

  it("have a discount and a tax where one of the lines has them", async () => {
    const lines = [
      aLine({ description: "Paper", amount: "1000.00", discount_rate: "10", tax: "200.00" }),
      aLine({ description: "Pens", amount: "0.00" }),
    ];
    open({ ...flagged, line_items: lines });
    expect(await heads()).toEqual([
      "Description",
      "Quantity",
      "Unit price",
      "Discount %",
      "Discount",
      "Tax %",
      "Tax",
      "Amount",
      "Remove",
    ]);
    expect(await box("Line 1, discount %")).toHaveValue("10");
    expect(await box("Line 1, tax")).toHaveValue("200.00");
    expect(await box("Line 2, tax")).toHaveValue("");
  });

  it("can be asked for, to enter a discount that was missed", async () => {
    const { user, sent } = open(flagged);
    await user.click(await screen.findByRole("button", { name: "Show discount and tax" }));
    expect(screen.queryByRole("button", { name: "Show discount and tax" })).toBeNull();
    await user.type(await box("Line 1, discount %"), "10%");
    await user.click(button("Save"));
    await waitFor(() => expect(sent("PATCH")).toHaveLength(1));
    expect(sent("PATCH")[0]?.body).toEqual({ line_items: [{ was: 0, discount_rate: "10" }] });
  });
});

describe("an invoice with many lines", () => {
  it("is touched only where somebody types", async () => {
    const line_items = Array.from({ length: 60 }, (_, index) =>
      aLine({ description: `Article ${index}`, quantity: "4", amount: "10.00" }),
    );
    // Whatever is drawn again, React compares with what the box says.
    const read = vi.spyOn(HTMLInputElement.prototype, "value", "get");
    const { user } = open({ ...flagged, line_items });
    const last = await box("Line 60, description");
    await user.click(last);
    read.mockClear();
    await user.type(last, "s");
    const touched = new Set(read.mock.contexts as HTMLInputElement[]);
    read.mockRestore();
    expect(last).toHaveValue("Article 59s");
    expect([...touched].filter(({ id }) => id.includes("line_items"))).toEqual([last]);
  });
});

describe("lines that were hard to read", () => {
  const status = { description: "uncertain" } as const;
  const blurred = anInvoice({
    ...clean,
    review_status: "needs_review",
    line_items: [
      aLine({ description: "Paper", amount: "400.00", status }),
      aLine({ description: "Pens", amount: "100.00" }),
      aLine({ description: "Lyengar stamps", amount: "500.00", status }),
    ],
    issues: [anIssue({ field: "line_items.0.description", message: "2 lines were hard to read." })],
  });

  it("are gone through with Enter", async () => {
    const { user, sent } = open(blurred);
    await waitFor(async () => expect(await box("Line 1, description")).toHaveFocus());
    expect(await box("Line 1, description")).toHaveAccessibleDescription("Hard to read");
    expect(await box("Line 2, description")).not.toHaveAccessibleDescription("Hard to read");

    await user.keyboard("{Enter}");
    const third = await box("Line 3, description");
    expect(third).toHaveFocus();
    expect(await box("Line 1, description")).not.toHaveAccessibleDescription("Hard to read");
    await user.clear(third);
    await user.type(third, "Iyengar stamps{Enter}");
    expect(button("Save and approve")).toHaveFocus();
    await user.click(button("Save"));

    await waitFor(() => expect(sent("PATCH")).toHaveLength(1));
    expect(sent("PATCH")[0]?.body).toEqual({
      line_items: [
        { was: 0, description: "Paper" },
        { was: 1 },
        { was: 2, description: "Iyengar stamps" },
      ],
    });
  });

  it("can be called right all at once", async () => {
    const { user, sent } = open(blurred);
    await user.click(await screen.findByRole("button", { name: "These 2 lines are right" }));
    expect(screen.queryByRole("button", { name: /right$/ })).toBeNull();
    expect(screen.getByText(/Changed, checked again when you save/)).toBeVisible();
    await user.click(button("Save"));
    await waitFor(() => expect(sent("PATCH")).toHaveLength(1));
    expect(sent("PATCH")[0]?.body).toEqual({
      line_items: [
        { was: 0, description: "Paper" },
        { was: 1 },
        { was: 2, description: "Lyengar stamps" },
      ],
    });
  });

  it("say which one is left", async () => {
    const { user } = open(blurred);
    await waitFor(async () => expect(await box("Line 1, description")).toHaveFocus());
    await user.keyboard("{Enter}");
    expect(button("Line 3 is right")).toBeVisible();
  });

  it("say which value was left empty", async () => {
    const status = { description: "uncertain", amount: "rejected" } as const;
    const line = aLine({ description: "Paper", amount: null, status });
    open(anInvoice({ ...blurred, line_items: [line] }));
    expect(await box("Line 1, amount")).toHaveAccessibleDescription("Left empty");
    expect(await box("Line 1, description")).toHaveAccessibleDescription("Hard to read");
  });

  it("are only looked at by somebody who may only look", async () => {
    open(blurred, { role: "viewer" });
    expect(await box("Line 1, description")).toHaveAccessibleDescription("Hard to read");
    expect(screen.queryByRole("button", { name: /right$/ })).toBeNull();
  });
});

describe("what is known about a value", () => {
  const choice = (name: string) => screen.findByRole("combobox", { name });

  it("is heard with its box", async () => {
    const { user } = open(flagged);
    expect(await box("Supplier")).toHaveAccessibleDescription("Check this");
    expect(await box("Total")).toHaveAccessibleDescription("Doesn’t add up");
    const subtotal = await box("Subtotal");
    expect(subtotal).not.toHaveAccessibleDescription();
    await user.type(subtotal, "1");
    expect(subtotal).toHaveAccessibleDescription("Changed");
  });

  it("is heard before what stands below the value", async () => {
    const supplier_name = aField("Acme L", { status: "uncertain", note: "It may be cut off." });
    open({ ...flagged, fields: { ...flagged.fields, supplier_name } });
    expect(await box("Supplier")).toHaveAccessibleDescription("Check this It may be cut off.");
  });

  it("is heard where a value is chosen, too", async () => {
    const currency = aField("USD", { status: "uncertain" });
    const { user } = open({ ...flagged, fields: { ...flagged.fields, currency } });
    expect(await choice("Currency")).toHaveAccessibleDescription("Check this");
    const type = await choice("Type");
    expect(type).not.toHaveAccessibleDescription();
    await user.selectOptions(type, "Receipt");
    expect(type).toHaveAccessibleDescription("Changed");
  });

  it("asks about the type like about any other value", async () => {
    const message = "This looks like a quotation, not an invoice.";
    const { user, sent } = open({
      ...clean,
      review_status: "needs_review",
      issues: [anIssue({ code: "not_an_invoice", field: "document_type", message })],
    });
    const type = await choice("Type");
    await waitFor(() => expect(type).toHaveFocus());
    expect(type).toHaveAccessibleDescription("Check this");
    await user.click(button("Type is right"));
    expect(type).toHaveFocus();
    expect(type).toHaveAccessibleDescription("Confirmed");
    expect(screen.queryByRole("button", { name: "Type is right" })).toBeNull();
    await user.keyboard("{Escape}");
    expect(type).toHaveAccessibleDescription("Check this");
    await user.keyboard("{Enter}");
    expect(button("Save and approve")).toHaveFocus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(sent("PATCH")[0]?.body).toEqual({ document_type: "invoice" }));
  });

  it("says between which currencies to choose, and doesn't call an empty one right", async () => {
    const currency = aField(null, {
      status: "uncertain",
      note: "“kr” could be DKK, NOK or SEK.",
      evidence: { page: 1, quote: "kr", box: [0.7, 0.8, 0.72, 0.82] },
    });
    const { user, sent } = open({
      ...clean,
      review_status: "needs_review",
      currency: null,
      fields: { ...clean.fields, currency },
      issues: [anIssue({ code: "uncertain_value", field: "currency" })],
    });
    const box = await choice("Currency");
    await waitFor(() => expect(box).toHaveFocus());
    expect(box).toHaveAccessibleDescription("Check this “kr” could be DKK, NOK or SEK.");
    expect(screen.queryByRole("button", { name: "Currency is right" })).toBeNull();
    await user.keyboard("{Enter}");
    await user.click(button("Approve"));
    await waitFor(() => expect(sent("POST")).toHaveLength(1));
    expect(sent("PATCH")).toHaveLength(0);
  });

  it("is heard with the values of a line", async () => {
    const line_items = [
      aLine({ description: "Paper", quantity: "4", unit_price: "250", amount: "900.00" }),
      aLine({ description: "Pens" }),
    ];
    const issues = [
      anIssue({ code: "line_amount_mismatch", severity: "error", field: "line_items.0.amount" }),
      anIssue({ code: "line_amount_missing", field: "line_items.1.amount" }),
    ];
    open({ ...flagged, line_items, issues });
    expect(await box("Line 1, amount")).toHaveAccessibleDescription("Doesn’t add up");
    expect(await box("Line 2, amount")).toHaveAccessibleDescription("Check this");
    expect(await box("Line 1, quantity")).not.toHaveAccessibleDescription();
  });
});

describe("somebody who only has a keyboard", () => {
  it("goes on from the box that was called right", async () => {
    const { user } = open(flagged);
    await waitFor(async () => expect(await box("Supplier")).toHaveFocus());
    await user.tab();
    expect(button("Supplier is right")).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(screen.queryByRole("button", { name: "Supplier is right" })).toBeNull();
    expect(await box("Supplier")).toHaveFocus();
  });

  it("goes on with what is left to check after the lines were called right", async () => {
    const line_items = [
      aLine({ description: "Paper", amount: "1000.00", status: { description: "uncertain" } }),
    ];
    const { user } = open({ ...flagged, line_items });
    (await screen.findByRole("button", { name: "Line 1 is right" })).focus();
    await user.keyboard("{Enter}");
    expect(await box("Total")).toHaveFocus();
  });

  it("goes on from the most important button when the one that was pressed is gone", async () => {
    const { user, sent } = open(clean);
    await user.type(await box("Supplier"), "!");
    button("Save").focus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(sent("PATCH")).toHaveLength(1));
    await waitFor(() => expect(button("Approve")).toHaveFocus());

    await user.type(await box("Supplier"), "?");
    button("Discard").focus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(button("Approve")).toHaveFocus());
  });

  it("is back on the button that was pressed if that didn't work", async () => {
    const { user, path, record, sent } = open(clean);
    let isDown = true;
    api.answer({
      [`PATCH ${path}`]: () =>
        isDown ? problem(503, "unavailable", "The service is busy.") : { ...record, version: 2 },
    });
    await user.type(await box("Supplier"), "!");
    button("Save").focus();
    await user.keyboard("{Enter}");
    expect(await screen.findByText("The service is busy.")).toBeVisible();
    await waitFor(() => expect(button("Save")).toHaveFocus());

    // Once more, and nothing but that: it must not be approved as well.
    isDown = false;
    await user.keyboard("{Enter}");
    await waitFor(() => expect(button("Approve")).toHaveFocus());
    expect(sent("PATCH")).toHaveLength(2);
    expect(sent("POST")).toHaveLength(0);
  });

  it("isn't called back by a button after going somewhere else", async () => {
    const { user, client } = open(flagged);
    const total = await box("Total");
    await user.clear(total);
    await user.type(total, "1200");
    button("Save").focus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(button("Approve")).toHaveFocus());
    await user.click(document.body);
    expect(document.body).toHaveFocus();
    // News about the next invoice draws the bar again. The space bar must scroll, not approve.
    act(() => client.setQueriesData({ queryKey: nextInvoiceKey }, { record_id: null, waiting: 0 }));
    await waitFor(() => expect(screen.queryByRole("link", { name: /Skip|Next one/ })).toBeNull());
    expect(document.body).toHaveFocus();
  });

  it("goes on from there after reopening an invoice, too", async () => {
    const { user } = open({ ...clean, review_status: "approved" });
    (await screen.findByRole("button", { name: "Reopen" })).focus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(button("Approve")).toHaveFocus());
  });

  it("stays in a box when something is saved from there", async () => {
    const { user, sent } = open(clean);
    await user.type(await box("Supplier"), "!");
    await user.keyboard("{Control>}s{/Control}");
    await waitFor(() => expect(sent("PATCH")).toHaveLength(1));
    await waitFor(() => expect(button("Approve")).toBeEnabled());
    expect(await box("Supplier")).toHaveFocus();
  });

  it("starts at the title of an invoice where nothing needs a look", async () => {
    open(clean);
    expect(await screen.findByRole("heading", { name: "Invoice INV-7" })).toHaveFocus();
  });
});

describe("deciding", () => {
  it("approves and goes on to the next invoice", async () => {
    const { user, sent } = open(clean);
    await box("Supplier");
    await user.click(button("Approve"));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/review/${NEXT}`));
    expect(sent("POST")[0]?.body).toEqual({ decision: "approved" });
    expect(screen.getByText("Approved: INV-7")).toBeVisible();
  });

  it("takes an approval back", async () => {
    const { user, sent, record } = open(clean);
    await box("Supplier");
    await user.click(button("Approve"));
    await user.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() => expect(router.push).toHaveBeenLastCalledWith(`/review/${record.id}`));
    expect(sent("POST")[1]?.body).toEqual({ decision: "open" });
  });

  it("approves something that doesn't add up only when told so in words", async () => {
    const { user, sent } = open(flagged);
    await box("Supplier");
    await user.keyboard("{Control>}{Enter}{/Control}");
    expect(sent("POST")).toHaveLength(0);
    expect(button("Approve as it is")).toHaveFocus();
    await user.click(button("Approve as it is"));
    await waitFor(() => expect(sent("POST")[0]?.body).toEqual({ decision: "approved" }));
  });

  it("saves but doesn't approve while the new values don't add up either", async () => {
    const { user, sent, path, record } = open(flagged);
    api.answer({ [`PATCH ${path}`]: () => ({ ...flagged, id: record.id, version: 2 }) });
    const total = await box("Total");
    await user.clear(total);
    await user.type(total, "1400");
    await user.click(button("Save and approve"));

    expect(await screen.findByText(/Saved, but not approved/)).toBeVisible();
    expect(sent("POST")).toHaveLength(0);
    expect(router.push).not.toHaveBeenCalled();
  });

  it("keeps what was typed when somebody else was faster", async () => {
    const { user, path, sent, record } = open(flagged);
    api.answer({
      [`PATCH ${path}`]: () =>
        problem(412, "changed_meanwhile", "Someone else changed this invoice in the meantime."),
      [`GET ${path}`]: () => ({ ...flagged, id: record.id, version: 5 }),
    });
    const total = await box("Total");
    await user.clear(total);
    await user.type(total, "1200");
    await user.click(button("Save"));

    expect(await screen.findByRole("alert")).toHaveTextContent("Someone else changed this");
    await user.click(button("Load their changes"));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(total).toHaveValue("1,200.00");
    await user.click(button("Save"));
    await waitFor(() => expect(sent("PATCH")).toHaveLength(2));
    expect(sent("PATCH")[1]?.headers.get("if-match")).toBe('"5"');
  });

  it("shows a refusal at the box it is about", async () => {
    const { user, path } = open(flagged);
    api.answer({
      [`PATCH ${path}`]: () =>
        problem(422, "invalid_value", "Use at most 500 characters.", [
          { field: "invoice_number", message: "Use at most 500 characters." },
        ]),
    });
    const number = await box("Invoice number");
    await user.type(number, "x");
    await user.click(button("Save"));
    await waitFor(() => expect(number).toBeInvalid());
    expect(number).toHaveAccessibleDescription("Use at most 500 characters.");
  });

  it("can only be changed again after it was reopened", async () => {
    const { user, sent } = open({
      ...clean,
      review_status: "approved",
      reviewed_by: "Kim",
      reviewed_at: "2026-05-21T09:00:00Z",
    });
    const total = await box("Total");
    expect(total).toHaveAttribute("readonly");
    expect(screen.getByText(/Approved by Kim/)).toBeVisible();

    await user.click(button("Reopen"));
    await waitFor(() => expect(sent("POST")[0]?.body).toEqual({ decision: "open" }));
    await waitFor(() => expect(total).not.toHaveAttribute("readonly"));
  });

  it("lets somebody who may only look things up look", async () => {
    open(flagged, { role: "viewer" });
    expect(await box("Total")).toHaveAttribute("readonly");
    for (const name of [/approve/i, /save/i, /set aside/i, /add a line/i]) {
      expect(screen.queryByRole("button", { name })).toBeNull();
    }
  });

  it("can't be changed while its document is being read again", async () => {
    open({ ...flagged, document: { ...flagged.document, status: "processing" } });
    expect(await box("Total")).toHaveAttribute("readonly");
    expect(screen.getByText(/being read again/)).toBeVisible();
  });
});

describe("the place of an invoice in its file", () => {
  it("is a page when it was printed", async () => {
    open({ ...clean, first_page: 2, last_page: 3 });
    expect(await screen.findByRole("link", { name: "march.pdf pages\u00a02–3" })).toBeVisible();
  });

  it("goes without saying when there is only one page", async () => {
    open({ ...clean, document: { ...clean.document, page_count: 1 } });
    expect(await screen.findByRole("link", { name: "march.pdf" })).toBeVisible();
  });

  it("is a row when it comes from a ledger", async () => {
    open({
      ...clean,
      document: { ...clean.document, filename: "year.xlsx", kind: "spreadsheet" },
      sheet: "Ledger",
      row: 1409,
    });
    const link = await screen.findByRole("link", { name: "year.xlsx sheet Ledger, row\u00a01409" });
    expect(link).toBeVisible();
  });
});

describe("a page with more than one invoice on it", () => {
  const issue = anIssue({
    code: "other_documents",
    message: "There is another document on the page that was not read: “INV-78”.",
  });

  it("lets somebody type in the one that wasn't read", async () => {
    const { user, record } = open({ ...clean, first_page: 3, last_page: 3, issues: [issue] });
    const path = `/v1/documents/${record.document_id}/records`;
    api.answer({ [`POST ${path}`]: () => ({ id: "new-one" }) });
    await user.click(await screen.findByRole("button", { name: "Type in another one" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/review/new-one"));
    const [sent] = api.asked.filter((one) => one.path === path);
    expect(sent?.body).toEqual({ first_page: 3 });
    // Until that invoice is on screen, a second press would make a second one.
    expect(button("Type in another one")).toBeDisabled();
  });

  it("only says so to somebody who may not change anything", async () => {
    open({ ...clean, issues: [issue] }, { role: "viewer" });
    expect(await screen.findByText(issue.message)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Type in another one" })).not.toBeInTheDocument();
  });
});

describe("unsaved changes", () => {
  it("are still there after a look at something else", async () => {
    const first = open(flagged);
    await first.user.type(await box("Invoice number"), "8");
    first.unmount();

    open(first.record, { own: false });
    expect(await box("Invoice number")).toHaveValue("INV-78");
    expect(button("Save")).toBeVisible();
  });

  it("don't confirm a value that somebody else has changed since", async () => {
    const { user, path, sent, record } = open(flagged);
    await user.click(await screen.findByRole("button", { name: "Supplier is right" }));
    const theirs = {
      ...flagged,
      id: record.id,
      version: 2,
      fields: { ...flagged.fields, supplier_name: aField("Apex Ltd", { status: "uncertain" }) },
    };
    api.answer({
      [`GET ${path}`]: () => theirs,
      [`PATCH ${path}`]: () => problem(412, "changed_meanwhile", "Someone else changed this."),
    });
    await user.click(button("Save"));
    await user.click(await screen.findByRole("button", { name: "Load their changes" }));
    await waitFor(async () => expect(await box("Supplier")).toHaveValue("Apex Ltd"));
    expect(screen.queryByText("Confirmed")).toBeNull();
    expect(sent("PATCH")).toHaveLength(1);
  });
});
