import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ComparisonDetail, Pair, Role } from "@/lib/api/types";
import "../../../tests/clock";
import { fakeApi, problem } from "../../../tests/api";
import { router } from "../../../tests/navigation";
import { aComparison, aPair, aSide } from "../../../tests/samples";
import { show } from "../../../tests/show";
import { ReportScreen } from "./report-screen";

vi.mock("next/navigation", () => import("../../../tests/navigation"));
vi.mock("next/link", () => import("../../../tests/link"));

const api = fakeApi();
const summary = {
  matched: 9,
  mismatched: 2,
  left_only: 0,
  right_only: 1,
  left_total: { EUR: "1010.00", GBP: "5.00", USD: "7.00" },
  right_total: { EUR: "1022.50", GBP: "5.00", USD: "7.00" },
};

const theirs = (change = {}) =>
  aSide({ record_id: "r2", document_id: "right", filename: "theirs.pdf", page: 5, ...change });

const different = aPair({
  position: 4,
  status: "mismatched",
  left: aSide({ page: 4, total: "1200.00", subtotal: "1000.00" }),
  right: theirs({ total: "1212.50", subtotal: "1012.50" }),
  differences: [
    { field: "subtotal", left: "1000.00", right: "1012.50", delta: "12.50", right_field: null },
    { field: "total", left: "1200.00", right: "1212.50", delta: "12.50", right_field: null },
  ],
});
const redated = aPair({
  position: 6,
  status: "mismatched",
  left: aSide({ invoice_number: "INV-8", page: 6 }),
  right: theirs({ invoice_number: "INV-8", invoice_date: "2026-05-03", page: 7 }),
  differences: [
    {
      field: "invoice_date",
      left: "2026-04-03",
      right: "2026-05-03",
      delta: null,
      right_field: null,
    },
  ],
});
const alone = aPair({
  position: 12,
  status: "right_only",
  matched_on: null,
  left: null,
  right: theirs({ invoice_number: "INV-9" }),
});
const equal = aPair({ position: 1, right: theirs({ page: 1 }) });

function open({
  report = {},
  pairs = [equal, different, redated, alone],
  role,
  address = "/cross-check/c1",
}: {
  report?: Partial<ComparisonDetail>;
  pairs?: Pair[];
  role?: Role;
  address?: string;
} = {}) {
  history.replaceState(null, "", address);
  api.answer({
    "GET /v1/comparisons/c1": () => aComparison({ id: "c1", summary, ...report }),
    "GET /v1/comparisons/c1/pairs": ({ query }) => {
      const status = new URLSearchParams(query).get("status");
      return { pairs: pairs.filter((pair) => !status || pair.status === status), more: false };
    },
    "POST /v1/comparisons": () => aComparison({ id: "c2" }),
    "DELETE /v1/comparisons/c1": () => new Response(null, { status: 204 }),
  });
  return show(<ReportScreen id="c1" />, role);
}

const table = () => screen.findByRole("table", { name: "Invoices side by side" });
const groups = async () => (await within(await table()).findAllByRole("rowgroup")).slice(1);

describe("the report of a cross-check", () => {
  it("says what came out, and which sums differ", async () => {
    open();
    expect(
      await screen.findByText(
        "2 invoices differ and 1 is only on one side. The other 9 are equal.",
      ),
    ).toBeVisible();
    const totals = screen.getByRole("table", { name: "Totals" });
    const [, euros, ...rest] = within(totals).getAllByRole("row");
    expect(euros).toHaveTextContent("EUR1,010.001,022.50+12.50");
    expect(rest).toHaveLength(0);
    expect(screen.getByText("The totals in GBP and USD are equal.")).toBeVisible();
  });

  it("starts with what differs, field by field", async () => {
    open();
    const [first, second] = await groups();
    const [head, subtotal] = within(first as HTMLElement).getAllByRole("row");
    expect(head).toHaveTextContent("INV-7");
    expect(head).toHaveTextContent("Acme Ltd");
    expect(head).toHaveTextContent("1,200.00 EURpage 4");
    expect(head).toHaveTextContent("1,212.50 EURpage 5");
    expect(head).toHaveTextContent("+12.50");
    expect(subtotal).toHaveTextContent("Subtotal1,000.001,012.50+12.50");
    const [, date] = within(second as HTMLElement).getAllByRole("row");
    expect(date).toHaveTextContent("Invoice date3 Apr 20263 May 2026");
    expect(await groups()).toHaveLength(2);
  });

  it("marks the characters that are different", async () => {
    open();
    const [, second] = await groups();
    const marked = [...(second as HTMLElement).querySelectorAll("mark")];
    expect(marked.map((mark) => mark.textContent)).toEqual(["Apr", "May"]);
  });

  it("leads to both originals, and on from there in the same list", async () => {
    open();
    expect(await screen.findByRole("link", { name: "INV-7" })).toHaveAttribute(
      "href",
      "/cross-check/c1/pair?at=4&show=mismatched",
    );
  });

  it("can show what one side doesn't have", async () => {
    const { user } = open();
    await user.click(await screen.findByRole("button", { name: "Only in theirs.pdf 1" }));
    const [first] = await groups();
    await waitFor(async () => expect((await groups())[0]).toHaveTextContent("INV-9"));
    expect(first).toBeDefined();
    expect((await groups())[0]).toHaveTextContent("Not there");
    expect(location.search).toBe("?show=right_only");
    expect(screen.queryByRole("button", { name: /Only in ours\.pdf/ })).not.toBeInTheDocument();
  });

  it("shows everything when nothing differs", async () => {
    open({
      report: {
        summary: { ...summary, mismatched: 0, right_only: 0, right_total: summary.left_total },
      },
      pairs: [equal],
    });
    expect(await screen.findByText("All 9 invoices are equal on both sides.")).toBeVisible();
    expect((await groups())[0]).toHaveTextContent("Equal");
    expect(screen.queryByRole("table", { name: "Totals" })).not.toBeInTheDocument();
    expect(screen.getByText("The totals in EUR, GBP and USD are equal.")).toBeVisible();
  });

  it("names the file of each invoice when a side has several", async () => {
    open({
      report: {
        left: [
          { id: "left", filename: "ours.pdf", invoices: 1 },
          { id: "l2", filename: "more.pdf", invoices: 1 },
        ],
      },
    });
    const [first] = await groups();
    const sides = within(await table()).getAllByRole("columnheader");
    expect(sides.map((side) => side.textContent)).toEqual([
      "Invoice",
      "ours.pdf and 1 more",
      "theirs.pdf",
      "Difference",
    ]);
    expect(first).toHaveTextContent("ours.pdf page 4");
    expect(first).not.toHaveTextContent("theirs.pdf page 5");
  });

  it("says how a pair was found if not by its number", async () => {
    open({ pairs: [{ ...different, matched_on: "supplier, date and total" }] });
    expect(await screen.findByText("Paired by supplier, date and total")).toBeVisible();
  });
});

describe("what can be done with a report", () => {
  it("is compared again when something has changed since", async () => {
    const { user } = open({ report: { outdated: true } });
    expect(await screen.findByText(/changed since/)).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Compare again" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/cross-check/c2"));
    const [post] = api.asked.filter(({ method }) => method === "POST");
    expect(post?.body).toEqual({ name: "", left: ["left"], right: ["right"] });
  });

  it("can be downloaded and deleted", async () => {
    const { user } = open();
    expect(await screen.findByRole("link", { name: "Download as CSV" })).toHaveAttribute(
      "href",
      "/api/v1/comparisons/c1/export.csv",
    );
    await user.click(screen.getByRole("button", { name: "Delete" }));
    await user.click(await screen.findByRole("button", { name: "Delete this cross-check" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/cross-check"));
    expect(api.asked.some(({ method }) => method === "DELETE")).toBe(true);
  });

  it("is only read by somebody who may only look", async () => {
    open({ role: "viewer", report: { outdated: true } });
    expect(await screen.findByRole("link", { name: "Download as CSV" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Compare again" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete" })).not.toBeInTheDocument();
  });

  it("explains that it is gone", async () => {
    open();
    api.answer({
      "GET /v1/comparisons/c1": () =>
        problem(404, "comparison_not_found", "This comparison does not exist any more."),
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("does not exist any more");
    expect(screen.getByRole("link", { name: "Go to all cross-checks" })).toHaveAttribute(
      "href",
      "/cross-check",
    );
  });
});
