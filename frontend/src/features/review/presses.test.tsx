import { fireEvent, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { InvoiceDetail } from "@/lib/api/types";
import { clock } from "../../../tests/clock";
import { api, box, button, clean, flagged, later, open } from "../../../tests/desk";
import { router } from "../../../tests/navigation";
import { aField, anIssue } from "../../../tests/samples";
import { aMoment, show } from "../../../tests/show";
import { ReviewScreen } from "./review-screen";

vi.mock("next/navigation", () => import("../../../tests/navigation"));
vi.mock("next/link", () => import("../../../tests/link"));

type Opened = ReturnType<typeof open>;

/** Every step from here on is taken as fast as it can be. */
beforeEach(() => {
  clock.hurried = true;
});

/** Somebody has had a look. */
function pause() {
  clock.now += 600;
}

/** What a browser does with Enter on a button: a press, and another one for as long as it is held. */
function pressEnter(on: Element, { repeat = false } = {}) {
  const goesOn = fireEvent.keyDown(on, { key: "Enter", repeat });
  if (goesOn && on instanceof HTMLButtonElement && !on.disabled) fireEvent.click(on);
}

/** A screen that follows the router. */
function Site({ first }: { first: string }) {
  const [at, setAt] = useState(first);
  router.push.mockImplementation((to: string) => setAt(to.replace("/review/", "")));
  return <ReviewScreen id={at} />;
}

const queryButton = (name: string) => screen.queryByRole("button", { name });

describe("two presses in quick succession", () => {
  /** An invoice, and the one that comes after it. */
  function openTwo() {
    const second = { ...clean, id: "second", invoice_number: "INV-8" };
    const first = open(clean);
    first.unmount();
    api.answer({
      "GET /v1/review/next": () => ({ record_id: second.id, document_id: "d", waiting: 1 }),
      [`GET /v1/records/${second.id}`]: () => second,
      [`POST /v1/records/${second.id}/decision`]: () => ({
        ...second,
        review_status: "approved",
        version: 2,
      }),
    });
    const view = show(<Site first={first.record.id} />);
    const decided = (id: string) =>
      api.asked.filter(({ path }) => path === `/v1/records/${id}/decision`).length;
    return { ...first, ...view, decided };
  }

  it("don't approve the next invoice, which nobody has seen", async () => {
    const { user, decided, record } = openTwo();
    await box("Supplier");
    pause();
    await user.click(button("Approve"));
    expect(await screen.findByRole("heading", { name: /INV-8/ })).toBeVisible();
    await user.click(button("Approve"));
    await aMoment();
    expect(decided(record.id)).toBe(1);
    expect(decided("second")).toBe(0);

    pause();
    await user.click(button("Approve"));
    await waitFor(() => expect(decided("second")).toBe(1));
  });

  it("don't reopen the one that was just approved", async () => {
    const { user, decided, record } = openTwo();
    const next = later();
    api.answer({ "GET /v1/review/next": () => next.answer });
    await box("Supplier");
    pause();
    await user.click(button("Approve"));
    await waitFor(() => expect(decided(record.id)).toBe(1));
    expect(await screen.findByText("Approved: INV-7")).toBeVisible();
    // As long as the next one isn't there, nothing takes the place of the button.
    expect(queryButton("Reopen")).toBeNull();
    expect(button("Approve")).toBeDisabled();
    next.give({ record_id: "second", document_id: "d", waiting: 1 });
    expect(await screen.findByRole("heading", { name: /INV-8/ })).toBeVisible();
  });

  it("don't skip two invoices", async () => {
    open(clean);
    const skip = await screen.findByRole("link", { name: "Next one waiting" });
    // Stands in for the browser, which would go to another page.
    const follow = vi.fn((event: Event) => event.preventDefault());
    window.addEventListener("click", follow, { once: true });
    expect(fireEvent.click(skip)).toBe(false);
    expect(follow).not.toHaveBeenCalled();
    pause();
    fireEvent.click(skip);
    expect(follow).toHaveBeenCalledOnce();
  });

  async function fillTotal({ user }: Opened, text: string) {
    const total = await box("Total");
    await user.clear(total);
    await user.type(total, text);
    pause();
  }

  it("don't approve what was found not to add up in between", async () => {
    const view = open(flagged);
    api.answer({
      [`PATCH ${view.path}`]: () => ({ ...flagged, id: view.record.id, version: 2 }),
    });
    await fillTotal(view, "1400");
    await view.user.click(button("Save and approve"));
    await view.user.click(await screen.findByRole("button", { name: "Approve as it is" }));
    await aMoment();
    expect(view.sent("POST")).toHaveLength(0);

    pause();
    await view.user.click(button("Approve as it is"));
    await waitFor(() => expect(view.sent("POST")).toHaveLength(1));
  });

  it("don't set aside what was just saved", async () => {
    const view = open(flagged);
    await fillTotal(view, "1200");
    await view.user.click(button("Save"));
    await view.user.click(await screen.findByRole("button", { name: "Set aside" }));
    await aMoment();
    expect(view.sent("POST")).toHaveLength(0);
  });

  it("don't take the last doubtful value for the whole invoice", async () => {
    const fields = { ...clean.fields, supplier_name: aField("Acme Ltd", { status: "uncertain" }) };
    const issues = [anIssue({ field: "supplier_name", message: "It may be wrong." })];
    const view = open({ ...clean, review_status: "needs_review", fields, issues });
    await waitFor(async () => expect(await box("Supplier")).toHaveFocus());
    pause();
    pressEnter(await box("Supplier"));
    const main = button("Save and approve");
    expect(main).toHaveFocus();
    pressEnter(main);
    await aMoment();
    expect(view.sent("PATCH")).toHaveLength(0);
    pause();
    pressEnter(main);
    await waitFor(() => expect(view.sent("PATCH")).toHaveLength(1));
  });

  it("don't approve what doesn't add up", async () => {
    const { sent } = open(flagged);
    await box("Supplier");
    pause();
    fireEvent.keyDown(window, { key: "Enter", ctrlKey: true });
    expect(button("Approve as it is")).toHaveFocus();
    pressEnter(button("Approve as it is"));
    await aMoment();
    expect(sent("POST")).toHaveLength(0);
  });
});

describe("a click that changes its own button", () => {
  it("doesn't approve something else than it says", async () => {
    const { user, sent } = open(flagged);
    const total = await box("Total");
    await user.clear(total);
    await user.type(total, "1300");
    pause();
    // Leaving the box shows that nothing has changed, and with that the button is another one.
    await user.click(button("Save and approve"));
    await aMoment();
    expect(button("Approve as it is")).toBeVisible();
    expect(sent("POST")).toHaveLength(0);
  });
});

describe("a key that is held", () => {
  it("approves nothing", async () => {
    const { sent } = open(clean);
    await box("Supplier");
    pause();
    const goesOn = fireEvent.keyDown(window, { key: "Enter", ctrlKey: true, repeat: true });
    expect(goesOn).toBe(false);
    pressEnter(button("Approve"), { repeat: true });
    await aMoment();
    expect(sent("POST")).toHaveLength(0);
  });

  it("calls nothing right", async () => {
    open(flagged);
    await waitFor(async () => expect(await box("Supplier")).toHaveFocus());
    pause();
    pressEnter(await box("Supplier"), { repeat: true });
    pressEnter(await box("Line 1, quantity"), { repeat: true });
    expect(await box("Supplier")).toHaveFocus();
    expect(screen.queryByText("Confirmed")).toBeNull();
  });

  it("saves once", async () => {
    const { user, sent } = open(flagged);
    await user.type(await box("Invoice number"), "8");
    fireEvent.keyDown(window, { key: "s", ctrlKey: true });
    // The browser's own answer to this key is a dialog, so it is held back every time.
    expect(fireEvent.keyDown(window, { key: "s", ctrlKey: true, repeat: true })).toBe(false);
    await waitFor(() => expect(queryButton("Save")).toBeNull());
    expect(sent("PATCH")).toHaveLength(1);
  });
});

describe("an invoice that has just appeared", () => {
  const opened = async (invoice: InvoiceDetail) => {
    const view = open(invoice);
    await waitFor(async () => expect(await box("Supplier")).toHaveFocus());
    return view;
  };

  it("isn't confirmed by a key that was meant for the one before", async () => {
    await opened(flagged);
    pressEnter(await box("Supplier"));
    expect(screen.queryByText("Confirmed")).toBeNull();
    pause();
    pressEnter(await box("Supplier"));
    expect(screen.getByText("Confirmed")).toBeVisible();
  });

  it("can be typed into and saved at once", async () => {
    const { user, sent } = await opened(flagged);
    await user.type(await box("Invoice number"), "8");
    fireEvent.keyDown(window, { key: "s", ctrlKey: true });
    await waitFor(() => expect(sent("PATCH")[0]?.body).toEqual({ invoice_number: "INV-78" }));
  });
});
