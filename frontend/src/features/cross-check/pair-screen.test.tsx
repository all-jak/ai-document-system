import { screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { InvoiceDetail, Pair, PairInOrder } from "@/lib/api/types";
import { fakeApi, problem } from "../../../tests/api";
import { aComparison, aDocument, aField, anInvoice, aPair, aSide } from "../../../tests/samples";
import { show } from "../../../tests/show";
import { PairScreen } from "./pair-screen";

vi.mock("next/navigation", () => import("../../../tests/navigation"));
vi.mock("next/link", () => import("../../../tests/link"));

const api = fakeApi();
const theirs = (change = {}) =>
  aSide({ record_id: "r2", document_id: "right", filename: "theirs.pdf", page: 7, ...change });

const different = aPair({
  position: 4,
  status: "mismatched",
  left: aSide({ page: 4, subtotal: "1000.00" }),
  right: theirs({ subtotal: "1012.50", total: "1212.50" }),
  differences: [
    { field: "subtotal", left: "1000.00", right: "1012.50", delta: "12.50", right_field: null },
    { field: "total", left: "1200.00", right: "1212.50", delta: "12.50", right_field: null },
  ],
  not_compared: ["customer_name", "line_items"],
});

const on = (page: number, value: string) =>
  aField(value, { evidence: { page, quote: value, box: [0.1, 0.1, 0.3, 0.12] } });

const ours = anInvoice({
  id: "r1",
  document_id: "left",
  fields: { subtotal: on(4, "1000.00"), total: on(5, "1200.00") },
});
const other = anInvoice({
  id: "r2",
  document_id: "right",
  fields: { subtotal: on(7, "1012.50"), total: on(8, "1212.50") },
});

function open({
  pair = different,
  order = {},
  left = ours,
  right = other,
  answers = {},
}: {
  pair?: Pair;
  order?: Partial<PairInOrder>;
  left?: InvoiceDetail;
  right?: InvoiceDetail;
  answers?: Record<string, () => unknown>;
} = {}) {
  history.replaceState(null, "", "/cross-check/c1/pair?at=4&show=mismatched");
  const file = (id: string, filename: string) => () => ({
    ...aDocument({ id, filename, page_count: 12 }),
    issues: [],
  });
  api.answer({
    "GET /v1/comparisons/c1": () =>
      aComparison({
        id: "c1",
        summary: {
          matched: 9,
          mismatched: 3,
          left_only: 1,
          right_only: 0,
          left_total: {},
          right_total: {},
        },
      }),
    "GET /v1/comparisons/c1/pairs/4": () => ({
      pair,
      number: 1,
      previous: null,
      next: 6,
      ...order,
    }),
    "GET /v1/comparisons/c1/pairs/6": () => ({
      pair: { ...pair, position: 6, left: { ...pair.left, invoice_number: "INV-8" } },
      number: 2,
      previous: 4,
      next: null,
    }),
    "GET /v1/documents/left": file("left", "ours.pdf"),
    "GET /v1/documents/right": file("right", "theirs.pdf"),
    "GET /v1/records/r1": () => left,
    "GET /v1/records/r2": () => right,
    ...answers,
  });
  return show(<PairScreen id="c1" />);
}

const side = (name: string) => within(screen.getByRole("region", { name }));
const pageOf = async (name: string) => {
  await screen.findByRole("region", { name });
  return side(name).findByRole("spinbutton", { name: "Page" });
};
const table = () => screen.findByRole("table", { name: "What differs" });
const row = async (label: string) =>
  within(await table()).getByRole("row", { name: new RegExp(`^${label}`) });

describe("a pair with differences", () => {
  it("says what differs above the two originals", async () => {
    open();
    expect(await screen.findByRole("heading", { name: "INV-7" })).toBeVisible();
    expect(screen.getByText("Acme Ltd")).toBeVisible();
    expect(await row("Subtotal")).toHaveTextContent("Subtotal1,000.001,012.50+12.50");
    expect(await row("Total")).toHaveTextContent("Total1,200.001,212.50+12.50");
    expect(await pageOf("ours.pdf")).toHaveValue(4);
    expect(await pageOf("theirs.pdf")).toHaveValue(7);
  });

  it("turns both files to the value that is chosen", async () => {
    const { user } = open();
    await waitFor(async () => expect(await pageOf("ours.pdf")).toHaveValue(4));
    const total = within(await row("Total")).getByRole("button", { name: "Total" });
    await user.click(total);
    expect(total).toHaveAttribute("aria-pressed", "true");
    expect(await pageOf("ours.pdf")).toHaveValue(5);
    expect(await pageOf("theirs.pdf")).toHaveValue(8);
  });

  it("comes back from another page when the value is chosen again", async () => {
    const { user } = open();
    await pageOf("ours.pdf");
    await user.click(side("ours.pdf").getByRole("button", { name: "Next page" }));
    expect(await pageOf("ours.pdf")).toHaveValue(5);
    expect(await pageOf("theirs.pdf")).toHaveValue(7);
    await user.click(within(await row("Subtotal")).getByRole("button", { name: "Subtotal" }));
    expect(await pageOf("ours.pdf")).toHaveValue(4);
  });

  it("lists what is equal, and what only one side has", async () => {
    open();
    const equal = within(await screen.findByRole("group", { name: "Equal" }));
    expect(equal.getAllByRole("button").map((button) => button.textContent)).toEqual([
      "Invoice number",
      "Invoice date",
      "Supplier",
      "Currency",
      "Tax",
    ]);
    expect(screen.getByText("Not on both sides: customer and line items")).toBeVisible();
  });

  it("leads to each invoice, and back to the report", async () => {
    open();
    const names = within(await table()).getAllByRole("link");
    expect(names.map((link) => link.getAttribute("href"))).toEqual(["/review/r1", "/review/r2"]);
    expect(screen.getByRole("link", { name: "Back to the report" })).toHaveAttribute(
      "href",
      "/cross-check/c1?show=mismatched",
    );
  });

  it("tells what somebody has corrected since", async () => {
    const corrected = aField("1200.00", { status: "corrected" });
    open({ right: { ...other, fields: { ...other.fields, total: corrected } } });
    await waitFor(async () =>
      expect(await row("Total")).toHaveTextContent("1,212.50now 1,200.00+12.50"),
    );
    expect(await row("Subtotal")).not.toHaveTextContent("now");
  });
});

describe("going through the pairs", () => {
  it("goes on to the next one, by button or key", async () => {
    const { user } = open();
    expect(await screen.findByText("1 of 3 different")).toBeVisible();
    expect(screen.getByRole("button", { name: "Previous invoice" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Next invoice" }));
    expect(await screen.findByRole("heading", { name: "INV-8" })).toBeVisible();
    expect(screen.getByText("2 of 3 different")).toBeVisible();
    expect(location.search).toBe("?at=6&show=mismatched");
    await user.keyboard("k");
    expect(await screen.findByRole("heading", { name: "INV-7" })).toBeVisible();
    await user.keyboard("j");
    expect(await screen.findByRole("heading", { name: "INV-8" })).toBeVisible();
  });

  it("asks for the neighbours in the same list", async () => {
    open();
    await screen.findByRole("heading", { name: "INV-7" });
    const [first] = api.asked.filter(({ path }) => path.endsWith("/pairs/4"));
    expect(first?.query).toBe("?status=mismatched");
  });
});

describe("a pair that isn't one, or not any more", () => {
  it("says what was looked for when an invoice is only on one side", async () => {
    open({
      pair: aPair({ position: 4, status: "left_only", matched_on: null, right: null }),
    });
    expect(await row("Total")).toHaveTextContent("Total1,200.00Not there");
    expect(side("theirs.pdf").getByText(/No invoice here has the number INV-7/)).toBeVisible();
    expect(side("theirs.pdf").getByRole("link", { name: "Search all files" })).toHaveAttribute(
      "href",
      "/search?q=INV-7",
    );
    await waitFor(async () => expect(await pageOf("ours.pdf")).toHaveValue(5));
    expect(screen.queryByRole("group", { name: "Equal" })).not.toBeInTheDocument();
  });

  it("still shows the page when the invoice isn't there any more", async () => {
    open({
      answers: {
        "GET /v1/records/r1": () => problem(404, "record_not_found", "This invoice is gone."),
      },
    });
    expect(await pageOf("ours.pdf")).toHaveValue(4);
    expect(await screen.findByText(/has been read again since/)).toBeVisible();
  });

  it("says that a file was deleted", async () => {
    open({
      answers: {
        "GET /v1/documents/right": () => problem(404, "document_not_found", "This file is gone."),
        "GET /v1/records/r2": () => problem(404, "record_not_found", "This invoice is gone."),
      },
    });
    expect(await screen.findByText("theirs.pdf has been deleted since.")).toBeVisible();
    expect(await pageOf("ours.pdf")).toHaveValue(4);
  });

  it("explains an address that leads nowhere", async () => {
    open({
      answers: {
        "GET /v1/comparisons/c1/pairs/4": () =>
          problem(404, "pair_not_found", "This comparison does not have such a pair."),
      },
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("does not have such a pair");
    expect(screen.getByRole("link", { name: "Back to the report" })).toBeVisible();
  });
});

describe("two files beside each other", () => {
  beforeEach(() => vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(560));

  it("turn their pages one at a time", async () => {
    const { user } = open();
    await pageOf("ours.pdf");
    await user.keyboard("{Alt>}{ArrowDown}{/Alt}");
    expect(await pageOf("ours.pdf")).toHaveValue(4);
    side("theirs.pdf").getByRole("region", { name: "The page itself" }).focus();
    await user.keyboard("{Alt>}{ArrowDown}{/Alt}");
    expect(await pageOf("theirs.pdf")).toHaveValue(8);
    expect(await pageOf("ours.pdf")).toHaveValue(4);
  });
});
