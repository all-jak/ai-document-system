import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { clock } from "../../../tests/clock";
import { box, button, clean, open } from "../../../tests/desk";
import { aLine, anIssue } from "../../../tests/samples";

vi.mock("next/navigation", () => import("../../../tests/navigation"));
vi.mock("next/link", () => import("../../../tests/link"));

const line_items = ["Paper", "Pens", "Ink"].map((description) =>
  aLine({ description, amount: "400.00" }),
);
const three = { ...clean, line_items };

const lines = () =>
  screen
    .getAllByRole<HTMLInputElement>("textbox", { name: /^Line \d, description$/ })
    .map(({ value }) => value);

describe("removing a line", () => {
  it("leads to the one that comes next, and in the end to adding one", async () => {
    const { user } = open(three);
    await box("Line 1, description");
    button("Remove line 2").focus();
    await user.keyboard("{Enter}");
    expect(lines()).toEqual(["Paper", "Ink"]);
    await waitFor(() => expect(button("Remove line 2")).toHaveFocus());
    await user.keyboard("{Enter}");
    await waitFor(() => expect(button("Remove line 1")).toHaveFocus());
    await user.keyboard("{Enter}");
    await waitFor(() => expect(button("Add a line")).toHaveFocus());
  });

  it("removes only one with a double click", async () => {
    const { user } = open(three);
    await box("Line 1, description");
    clock.now += 1000;
    clock.hurried = true;
    await user.click(button("Remove line 1"));
    await user.click(button("Remove line 1"));
    expect(lines()).toEqual(["Pens", "Ink"]);
  });

  it("can be undone, and everything else that was changed stays", async () => {
    const { user, sent } = open(three);
    await user.type(await box("Line 3, description"), "well");
    await user.click(button("Remove line 1"));
    await user.click(button("Bring back the removed line"));
    expect(lines()).toEqual(["Paper", "Pens", "Inkwell"]);
    await waitFor(async () => expect(await box("Line 1, description")).toHaveFocus());

    await user.click(button("Remove line 2"));
    await user.click(button("Remove line 1"));
    expect(lines()).toEqual(["Inkwell"]);
    await user.click(button("Bring back 2 removed lines"));
    expect(lines()).toEqual(["Paper", "Pens", "Inkwell"]);
    expect(screen.queryByRole("button", { name: /^Bring back/ })).toBeNull();

    await user.click(button("Save"));
    await waitFor(() => expect(sent("PATCH")).toHaveLength(1));
    expect(sent("PATCH")[0]?.body).toEqual({
      line_items: [{ was: 0 }, { was: 1 }, { was: 2, description: "Inkwell" }],
    });
  });
});

describe("a problem with a line", () => {
  it("leads to it wherever it is now, and nowhere once it is removed", async () => {
    const message = "Line 3 doesn’t add up.";
    const issue = anIssue({ code: "line_amount_mismatch", field: "line_items.2.amount", message });
    const { user } = open({ ...three, review_status: "needs_review", issues: [issue] });
    await box("Line 1, description");
    await user.click(button("Remove line 1"));
    await user.click(button(message));
    expect(await box("Line 2, amount")).toHaveFocus();
    await user.click(button("Remove line 2"));
    expect(screen.getByText(message)).toBeVisible();
    expect(screen.queryByRole("button", { name: new RegExp(message) })).toBeNull();
  });
});

describe("what appears with a button", () => {
  it("is where the keyboard goes on", async () => {
    const { user } = open({
      ...three,
      line_items: Array.from({ length: 70 }, (_, index) => aLine({ description: `${index}` })),
    });
    await user.click(await screen.findByRole("button", { name: "Show all 70 lines" }));
    await waitFor(async () => expect(await box("Line 61, description")).toHaveFocus());
    await user.click(button("Show discount and tax"));
    await waitFor(async () => expect(await box("Line 1, discount %")).toHaveFocus());
  });
});
