import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { FieldName, InvoiceDetail, LineItem } from "@/lib/api/types";
import { problem } from "../../../tests/api";
import { asksBeforeClosing } from "../../../tests/browser";
import { api, box, button, clean, flagged, later, open } from "../../../tests/desk";
import { aField, aLine } from "../../../tests/samples";

vi.mock("next/navigation", () => import("../../../tests/navigation"));
vi.mock("next/link", () => import("../../../tests/link"));

type Opened = ReturnType<typeof open>;

/** Types something else into a box. */
async function fill({ user }: Opened, name: string, text: string) {
  const input = await box(name);
  await user.clear(input);
  await user.type(input, text);
  return input;
}

const saveButton = () => screen.queryByRole("button", { name: "Save" });

describe("while a correction is being saved", () => {
  async function saving(view: Opened) {
    const answer = later();
    api.answer({ [`PATCH ${view.path}`]: () => answer.answer });
    await view.user.click(button("Save"));
    await waitFor(() => expect(view.sent("PATCH")).toHaveLength(1));
    return (after: Partial<InvoiceDetail> = {}) =>
      answer.give({ ...clean, id: view.record.id, version: 2, ...after });
  }

  it("what is typed stays, in the same box and in others", async () => {
    const view = open(flagged);
    const total = await fill(view, "Total", "1200");
    const finish = await saving(view);
    await fill(view, "Total", "1250");
    const number = await box("Invoice number");
    await view.user.type(number, "8");
    finish();
    await waitFor(() => expect(saveButton()).toBeEnabled());
    await view.user.keyboard("9");
    expect(number).toHaveValue("INV-789");
    expect(total).toHaveValue("1,250.00");

    api.answer({ [`PATCH ${view.path}`]: () => ({ ...clean, id: view.record.id, version: 3 }) });
    await view.user.click(button("Save"));
    await waitFor(() => expect(view.sent("PATCH")).toHaveLength(2));
    expect(view.sent("PATCH")[1]?.body).toEqual({ invoice_number: "INV-789", total: "1250.00" });
    expect(view.sent("PATCH")[1]?.headers.get("if-match")).toBe('"2"');
  });

  it("nothing jumps back to what it was before", async () => {
    const view = open(flagged);
    const total = await fill(view, "Total", "1200");
    const seen: string[] = [];
    const watcher = new MutationObserver(() => seen.push((total as HTMLInputElement).value));
    watcher.observe(document.body, { subtree: true, childList: true, attributes: true });
    const finish = await saving(view);
    finish();
    await waitFor(() => expect(saveButton()).toBeNull());
    watcher.disconnect();
    expect(new Set(seen)).toEqual(new Set(["1,200.00"]));
  });

  it("the page can be left", async () => {
    const view = open(flagged);
    await fill(view, "Total", "1200");
    const finish = await saving(view);
    view.unmount();
    expect(asksBeforeClosing()).toBe(true);
    finish();
    await waitFor(() => expect(asksBeforeClosing()).toBe(false));

    open({ ...clean, id: view.record.id, version: 2 }, { own: false });
    expect(await box("Total")).toHaveValue("1,200.00");
    expect(saveButton()).toBeNull();
  });

  it("a refusal leaves everything as it was typed", async () => {
    const view = open(flagged);
    const total = await fill(view, "Total", "1200");
    const answer = later();
    api.answer({ [`PATCH ${view.path}`]: () => answer.answer });
    await view.user.click(button("Save"));
    await fill(view, "Invoice number", "INV-8");
    answer.give(problem(500, "internal_error", "Something went wrong on the server."));
    expect(await screen.findByRole("alert")).toHaveTextContent("went wrong on the server");
    expect(total).toHaveValue("1,200.00");
    expect(await box("Invoice number")).toHaveValue("INV-8");
  });
});

describe("when somebody else has changed the invoice", () => {
  type Theirs = { fields?: Partial<Record<FieldName, string>>; lines?: LineItem[] } & Partial<
    Pick<InvoiceDetail, "document_type" | "review_status" | "reviewed_by">
  >;

  /** Tries to save, and loads what they have made of it when that is refused. */
  async function meet(view: Opened, { fields = {}, lines, ...others }: Theirs) {
    const changed = Object.entries(fields).map(([name, value]) => [
      name,
      aField(value, { status: "corrected" }),
    ]);
    const theirs = {
      ...flagged,
      id: view.record.id,
      version: 5,
      fields: { ...flagged.fields, ...Object.fromEntries(changed) },
      line_items: lines ?? flagged.line_items,
      ...others,
    };
    api.answer({
      [`PATCH ${view.path}`]: () => problem(412, "changed_meanwhile", "Someone else changed it."),
      [`GET ${view.path}`]: () => theirs,
    });
    await view.user.click(button("Save"));
    await view.user.click(await screen.findByRole("button", { name: "Load their changes" }));
    await waitFor(() => expect(screen.queryByText("Someone else changed it.")).toBeNull());
    await waitFor(() => expect(view.sent("GET").length).toBeGreaterThan(1));
    api.answer({ [`PATCH ${view.path}`]: () => ({ ...clean, id: view.record.id, version: 6 }) });
    return theirs;
  }

  async function saved(view: Opened) {
    await view.user.click(button("Save"));
    await waitFor(() => expect(view.sent("PATCH")).toHaveLength(2));
    return view.sent("PATCH")[1];
  }

  it("their values are shown beside what was typed elsewhere", async () => {
    const view = open(flagged);
    const total = await fill(view, "Total", "1200");
    await meet(view, { fields: { tax: "250.00" } });
    await waitFor(async () => expect(await box("Tax")).toHaveValue("250.00"));
    expect(total).toHaveValue("1,200.00");
    const second = await saved(view);
    expect(second?.body).toEqual({ total: "1200.00" });
    expect(second?.headers.get("if-match")).toBe('"5"');
  });

  it("asks which value is right where both have entered one", async () => {
    const view = open(flagged);
    const total = await fill(view, "Total", "1200");
    await meet(view, { fields: { total: "1250.00" } });
    const question = "Somebody else changed this to 1,250.00.";
    await waitFor(() => expect(total).toHaveAccessibleDescription(question));
    expect(total).toHaveValue("1,200.00");

    await view.user.click(button("Save"));
    expect(view.sent("PATCH")).toHaveLength(1);
    expect(total).toHaveFocus();

    await view.user.click(button("Keep mine"));
    expect(total).toHaveValue("1,200.00");
    expect(total).toBeValid();
    expect((await saved(view))?.body).toEqual({ total: "1200.00" });
  });

  it("leads to the value that both have changed", async () => {
    const view = open(flagged);
    const total = await fill(view, "Total", "1200");
    await meet(view, { fields: { total: "1250.00" } });
    await waitFor(() => expect(total).toHaveFocus());
  });

  it("says so if their changes can't be loaded, and can try again", async () => {
    const view = open(flagged);
    const total = await fill(view, "Total", "1200");
    api.answer({
      [`PATCH ${view.path}`]: () => problem(412, "changed_meanwhile", "Someone else changed it."),
      [`GET ${view.path}`]: () => problem(503, "unavailable", "The service is busy."),
    });
    await view.user.click(button("Save"));
    await view.user.click(await screen.findByRole("button", { name: "Load their changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The service is busy.");
    expect(total).toHaveValue("1,200.00");

    const fields = { ...flagged.fields, tax: aField("250.00", { status: "corrected" }) };
    const theirs = { ...flagged, id: view.record.id, version: 5, fields };
    api.answer({ [`GET ${view.path}`]: () => theirs });
    await view.user.click(button("Load their changes"));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(await box("Tax")).toHaveValue("250.00");
    expect(total).toHaveValue("1,200.00");
  });

  it("theirs can be taken over", async () => {
    const view = open(flagged);
    const total = await fill(view, "Total", "1200");
    await meet(view, { fields: { total: "1250.00" } });
    await view.user.click(await screen.findByRole("button", { name: "Use theirs" }));
    expect(total).toHaveValue("1,250.00");
    expect(total).toBeValid();
    expect(saveButton()).toBeNull();
  });

  it("asks about the sort of document too", async () => {
    const view = open(flagged);
    const type = await screen.findByRole("combobox", { name: "Type" });
    await view.user.selectOptions(type, "Receipt");
    await meet(view, { document_type: "credit_note" });
    const question = "Somebody else changed this to Credit note.";
    await waitFor(() => expect(type).toHaveAccessibleDescription(question));
    await view.user.click(button("Save"));
    expect(type).toHaveFocus();
    await view.user.click(button("Use theirs"));
    expect(type).toHaveValue("credit_note");
    expect(saveButton()).toBeNull();
  });

  it("asks about the lines as a whole when there are others now", async () => {
    const view = open(flagged);
    await fill(view, "Line 1, quantity", "5");
    await meet(view, {
      lines: [aLine({ description: "Card", amount: "400.00" }), aLine({ description: "Ink" })],
    });
    const lines = within(screen.getByRole("region", { name: "Line items" }));
    const question = "Somebody else changed the line items. There are 2 now.";
    expect(await lines.findByText(question)).toBeVisible();
    expect(await box("Line 1, description")).toHaveValue("Paper");
    await view.user.click(button("Save"));
    expect(view.sent("PATCH")).toHaveLength(1);

    await view.user.click(lines.getByRole("button", { name: "Use theirs" }));
    expect(await box("Line 1, description")).toHaveValue("Card");
    expect(await box("Line 2, description")).toHaveValue("Ink");
    expect(screen.queryByText(question)).toBeNull();
    expect(saveButton()).toBeNull();
  });

  it("an invoice that they have decided on shows their values, and keeps what was typed", async () => {
    const view = open(flagged);
    const total = await fill(view, "Total", "1200");
    const theirs = await meet(view, {
      fields: { total: "1250.00" },
      review_status: "approved",
      reviewed_by: "Kim",
    });
    await waitFor(() => expect(total).toHaveValue("1,250.00"));
    expect(total).toHaveAttribute("readonly");
    expect(screen.getByText(/What you changed here isn’t saved/)).toBeVisible();

    api.answer({
      [`POST ${view.path}/decision`]: () => ({
        ...theirs,
        review_status: "needs_review",
        version: 6,
      }),
    });
    await view.user.click(button("Reopen"));
    await waitFor(() => expect(total).toHaveValue("1,200.00"));
    expect(total).toHaveAccessibleDescription("Somebody else changed this to 1,250.00.");
  });

  it("what was typed can be given up once they have decided", async () => {
    const view = open(flagged);
    await fill(view, "Total", "1200");
    await meet(view, { review_status: "approved", reviewed_by: "Kim" });
    await view.user.click(await screen.findByRole("button", { name: "Discard it" }));
    expect(screen.queryByText(/isn’t saved/)).toBeNull();
    expect(asksBeforeClosing()).toBe(false);
  });

  it("an invoice that is gone takes with it what was typed", async () => {
    const view = open(flagged);
    await fill(view, "Total", "1200");
    expect(asksBeforeClosing()).toBe(true);
    const gone = () => problem(404, "record_not_found", "There is no such invoice.");
    api.answer({ [`PATCH ${view.path}`]: gone, [`GET ${view.path}`]: gone });
    await view.user.click(button("Save"));
    expect(await screen.findByText("There is no such invoice.")).toBeVisible();
    await waitFor(() => expect(asksBeforeClosing()).toBe(false));
  });
});

describe("a value of a line that the server refuses", () => {
  it("is shown at that line, although empty ones before it weren't sent", async () => {
    const view = open(flagged);
    await view.user.click(await screen.findByRole("button", { name: "Add a line" }));
    await view.user.click(button("Add a line"));
    await fill(view, "Line 3, description", "Ink");
    const message = "Use at most 500 characters.";
    api.answer({
      [`PATCH ${view.path}`]: () =>
        problem(422, "invalid_value", message, [{ field: "line_items.1.description", message }]),
    });
    await view.user.click(button("Save"));
    const ink = await box("Line 3, description");
    await waitFor(() => expect(ink).toBeInvalid());
    expect(ink).toHaveAccessibleDescription(`Line 3, description: ${message}`);
    expect(await box("Line 2, description")).toBeValid();
  });
});

describe("a doubtful value that is typed again as it was", () => {
  it("is confirmed with Enter", async () => {
    const view = open(flagged);
    await waitFor(async () => expect(await box("Supplier")).toHaveFocus());
    await view.user.keyboard("Acme Ltd{Enter}");
    expect(screen.getByText("Confirmed")).toBeVisible();
    await view.user.click(button("Save"));
    await waitFor(() => expect(view.sent("PATCH")[0]?.body).toEqual({ supplier_name: "Acme Ltd" }));
  });

  it("is confirmed with Enter although it is written in another way", async () => {
    const fields = { ...flagged.fields, total: aField("1300.00", { status: "uncertain" }) };
    const view = open({ ...flagged, fields, issues: [] });
    await fill(view, "Total", "1300{Enter}");
    expect(screen.getByText("Confirmed")).toBeVisible();
    await view.user.click(button("Save"));
    await waitFor(() => expect(view.sent("PATCH")[0]?.body).toEqual({ total: "1300.00" }));
  });
});
