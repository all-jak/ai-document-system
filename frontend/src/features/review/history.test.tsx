import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Step } from "@/lib/api/types";
import { api, flagged, open } from "../../../tests/desk";
import { aLine } from "../../../tests/samples";

vi.mock("next/navigation", () => import("../../../tests/navigation"));
vi.mock("next/link", () => import("../../../tests/link"));

function aStep(change: Partial<Step> = {}): Step {
  return {
    at: "2026-05-20T10:00:00Z",
    action: "corrected",
    user: "Robin",
    reason: null,
    changes: [],
    ...change,
  };
}

/** The values of a line as the history has them, and the place it had before. */
const line = (values: Parameters<typeof aLine>[0], was?: number | null) => {
  const { evidence: _, status: __, ...plain } = aLine(values);
  return was === undefined ? plain : { ...plain, was };
};

async function historyWith(...steps: Step[]) {
  const { user, path } = open(flagged);
  api.answer({ [`GET ${path}/history`]: () => steps });
  await user.click(await screen.findByText("History"));
  const list = (await screen.findByText(/Read by some-model/)).closest("ol");
  return within(list as HTMLElement);
}

/** What stands beside the name of each value that was changed. */
function changes(list: Awaited<ReturnType<typeof historyWith>>) {
  return list
    .getAllByRole("listitem")
    .filter((item) => !item.querySelector("li, p") && item.children.length === 2)
    .map((item) => [...item.children].map((part) => part.textContent));
}

const PAPER = { description: "Paper", quantity: "4", unit_price: "250.00", amount: "1000.00" };
const TONER = { description: "Toner", quantity: "1", unit_price: "80.00", amount: "80.00" };

describe("the history of an invoice", () => {
  it("says what became of each value", async () => {
    const list = await historyWith(
      aStep({
        changes: [
          { field: "total", old: "1300.00", new: "1200.00" },
          { field: "customer_name", old: null, new: "Buyer Inc" },
          { field: "shipping", old: "5.00", new: null },
          { field: "supplier_name", old: "Acme Ltd", new: "Acme Ltd" },
        ],
      }),
    );
    expect(list.getByText(/corrected it, /)).toHaveTextContent(/^Robin corrected it, /);
    expect(changes(list)).toEqual([
      ["Total", "1,300.00 became 1,200.00"],
      ["Customer", "Buyer Inc was added"],
      ["Shipping & other", "5.00 was removed"],
      ["Supplier", "Acme Ltd was confirmed"],
    ]);
  });

  it("says which values of which lines were changed", async () => {
    const list = await historyWith(
      aStep({
        changes: [
          {
            field: "line_items",
            old: [line(PAPER), line(TONER), line({ description: "Gift", amount: "5.00" })],
            new: [
              line({ ...PAPER, quantity: "5", tax_rate: "20" }, 0),
              line({ description: "Gift", amount: "5" }, 2),
              line({ description: "Postage", amount: "7.50" }, null),
              line({}, null),
            ],
          },
        ],
      }),
    );
    expect(changes(list)).toEqual([
      ["Line 1, quantity", "4 became 5"],
      ["Line 1, tax %", "20 was added"],
      ["Line 3", "Postage, 7.50 was added"],
      ["Line 4", "An empty line was added"],
      ["Line 2", "Toner, 80.00 was removed"],
    ]);
  });

  it("says so when somebody only confirmed what the lines say", async () => {
    const list = await historyWith(
      aStep({
        changes: [{ field: "line_items", old: [line(PAPER)], new: [line(PAPER, 0)] }],
      }),
    );
    expect(changes(list)).toEqual([["Line items", "1 line was confirmed"]]);
  });

  it("stays short when another system has replaced everything", async () => {
    const many = (amount: string) => Array.from({ length: 400 }, () => ({ ...PAPER, amount }));
    const list = await historyWith(
      aStep({
        changes: [
          {
            field: "line_items",
            old: many("1.00").map((one) => line(one)),
            new: many("2.00").map((one, index) => line(one, index)),
          },
        ],
      }),
    );
    expect(changes(list)).toHaveLength(50);
    expect(list.getByText("And 350 more changes")).toBeVisible();
  });

  it("names no reader for an invoice that somebody typed in", async () => {
    const { user, path } = open({ ...flagged, model: null });
    api.answer({ [`GET ${path}/history`]: () => [aStep({ action: "added" })] });
    await user.click(await screen.findByText("History"));
    expect(await screen.findByText(/added this invoice by hand/)).toBeVisible();
    expect(screen.queryByText(/Read by/)).toBeNull();
  });

  it("says why an invoice was reopened by itself", async () => {
    const list = await historyWith(
      aStep({ action: "open", user: null, reason: "ours.pdf was deleted" }),
      aStep({ action: "rejected", at: "2026-05-19T10:00:00Z", user: null }),
    );
    expect(list.getByText(/^Reopened because ours\.pdf was deleted, /)).toBeVisible();
    expect(list.getByText(/set it aside/)).toHaveTextContent(/^Somebody set it aside, /);
  });
});
