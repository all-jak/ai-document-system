import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Hit } from "@/lib/api/types";
import { fakeApi, problem } from "../../../tests/api";
import { aHit } from "../../../tests/samples";
import { show } from "../../../tests/show";
import { SearchScreen } from "./search-screen";

vi.mock("next/navigation", () => import("../../../tests/navigation"));
vi.mock("next/link", () => import("../../../tests/link"));

const api = fakeApi();

type Found = { hits: Hit[]; more: boolean };
type Asked = { q: string | null; offset: number; params: URLSearchParams };

function open(address: string, search: (asked: Asked) => Found | Response) {
  history.replaceState(null, "", address);
  api.answer({
    "GET /v1/options": () => ({
      max_upload_mb: 250,
      max_files_per_upload: 100,
      extensions: [".pdf"],
      currencies: ["CHF", "EUR", "USD"],
    }),
    "GET /v1/search": ({ query }) => {
      const params = new URLSearchParams(query);
      return search({ q: params.get("q"), offset: Number(params.get("offset")), params });
    },
  });
  return show(<SearchScreen />);
}

const box = () => screen.getByRole("searchbox", { name: "Search" });
const results = () => screen.findByRole("list", { name: "Results" });
const lastQuery = () => new URLSearchParams(api.asked.at(-1)?.query);

const TONER = aHit({
  record_id: "r1",
  invoice_number: "84851736",
  supplier_name: "Quinn and Sons Ltd",
  invoice_date: "2026-01-14",
  total: "2315.81",
  currency: "USD",
  status: "needs_review",
  filename: "batch.pdf",
  page: 2,
  snippet: [
    { text: "… 4 × ", match: false },
    { text: "laser", match: true },
    { text: " printer cartridge", match: false },
  ],
});

describe("searching", () => {
  it("lists the newest invoices until something is asked", async () => {
    open("/search", () => ({ hits: [TONER], more: false }));
    const [row] = within(await results()).getAllByRole("listitem");
    expect(row).toHaveTextContent("84851736");
    expect(screen.getByText("All invoices, latest uploads first")).toBeVisible();
    expect(box()).toHaveFocus();
  });

  it("finds something while it is being typed, and shows why it was found", async () => {
    const { user } = open("/search", ({ q }) => ({
      hits: q === "laser" ? [TONER] : [],
      more: false,
    }));
    await user.type(box(), "laser ");
    const link = await screen.findByRole("link", { name: "84851736" });
    expect(link).toHaveAttribute("href", "/review/r1");
    const row = link.closest("li") as HTMLElement;
    expect(row).toHaveTextContent("Quinn and Sons Ltd");
    expect(row).toHaveTextContent("14 Jan 2026");
    expect(row).toHaveTextContent("2,315.81");
    expect(row).toHaveTextContent("Needs review");
    expect(row).toHaveTextContent("batch.pdf page 2");
    expect(within(row).getByText("laser").tagName).toBe("MARK");
    expect(screen.getByText("1 result")).toBeVisible();
    // What was typed stays as it is, or the next word would stick to this one.
    expect(box()).toHaveValue("laser ");
    expect(new URLSearchParams(location.search).get("q")).toBe("laser ");
  });

  it("leads to the page when there is no invoice on it", async () => {
    open("/search?q=warranty", () => ({
      hits: [
        aHit({
          document_id: "d9",
          filename: "terms.pdf",
          page: 3,
          snippet: [{ text: "Warranty", match: true }],
        }),
      ],
      more: false,
    }));
    const link = await screen.findByRole("link", { name: "terms.pdf page\u00a03" });
    expect(link).toHaveAttribute("href", "/documents/d9?page=3");
    expect(screen.getByText("No invoice on this page")).toBeVisible();
  });

  it("names the row of something found in a ledger", async () => {
    open("/search?q=quinn", () => ({
      hits: [
        {
          ...TONER,
          kind: "spreadsheet",
          filename: "year.xlsx",
          sheet: "May",
          row: 12,
          document_type: "ledger_entry",
        },
      ],
      more: false,
    }));
    const row = (await screen.findByRole("link", { name: "84851736" })).closest("li");
    expect(row).toHaveTextContent("Ledger entry");
    expect(row).toHaveTextContent("year.xlsx sheet May, row 12");
  });

  it("says so when more couldn't be loaded, and keeps what is there", async () => {
    const { user } = open("/search?q=toner", ({ offset }) =>
      offset ? problem(503, "busy", "The server is busy.") : { hits: [TONER], more: true },
    );
    await user.click(await screen.findByRole("button", { name: "Show more results" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The server is busy.");
    expect(screen.getByRole("button", { name: "Show more results" })).toBeEnabled();
    expect(screen.getByRole("link", { name: "84851736" })).toBeVisible();
  });

  it("shows more when there is more", async () => {
    const all = Array.from({ length: 30 }, (_, index) =>
      aHit({ record_id: `r${index}`, invoice_number: `N-${index}` }),
    );
    const { user } = open("/search?q=n", ({ offset }) => ({
      hits: all.slice(offset, offset + 25),
      more: offset + 25 < all.length,
    }));
    expect(await screen.findByText("More than 25 results, best first")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Show more results" }));
    expect(await screen.findByRole("link", { name: "N-29" })).toBeVisible();
    expect(screen.getByText("30 results, best first")).toBeVisible();
  });

  it("goes from result to result with the arrow keys", async () => {
    const { user } = open("/search?q=n", () => ({
      hits: [1, 2].map((n) => aHit({ record_id: `r${n}`, invoice_number: `N-${n}` })),
      more: false,
    }));
    await screen.findByRole("link", { name: "N-1" });
    await user.click(box());
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("link", { name: "N-1" })).toHaveFocus();
    await user.keyboard("{ArrowDown}{ArrowDown}");
    expect(screen.getByRole("link", { name: "N-2" })).toHaveFocus();
    await user.keyboard("{ArrowUp}{ArrowUp}");
    expect(box()).toHaveFocus();
  });
});

describe("filters", () => {
  it("narrow the results and are kept in the address", async () => {
    const { user } = open("/search?q=toner", () => ({ hits: [TONER], more: false }));
    await results();
    await user.selectOptions(await screen.findByRole("combobox", { name: "State" }), "Approved");
    await user.selectOptions(screen.getByRole("combobox", { name: "Type" }), "Invoice");
    await user.selectOptions(await screen.findByRole("combobox", { name: "Currency" }), "USD");
    await user.type(screen.getByRole("textbox", { name: "Supplier" }), "quinn");
    await waitFor(() => expect(lastQuery().get("supplier")).toBe("quinn"));
    expect(Object.fromEntries(lastQuery())).toMatchObject({
      q: "toner",
      status: "approved",
      document_type: "invoice",
      currency: "USD",
    });
    expect(location.search).toBe(
      "?q=toner&state=approved&type=invoice&currency=USD&supplier=quinn",
    );
  });

  it("say what is wrong with an amount, and leave it out", async () => {
    const { user } = open("/search", () => ({ hits: [TONER], more: false }));
    const least = screen.getByRole("textbox", { name: "Total from" });
    await user.type(least, "a lot");
    const problem = "“a lot” is not an amount, so this box is ignored.";
    expect(await screen.findByText(problem)).toBeVisible();
    expect(least).toHaveAccessibleDescription(problem);
    expect(least).toBeInvalid();
    expect(api.asked.some(({ query }) => query.includes("total_min"))).toBe(false);
  });

  it("can all be cleared at once", async () => {
    const { user } = open("/search?q=toner&supplier=quinn&least=5", ({ params }) => ({
      hits: params.has("supplier") ? [] : [TONER],
      more: false,
    }));
    expect(await screen.findByText("Nothing found for “toner”")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Clear the filters" }));
    expect(await results()).toBeVisible();
    expect(location.search).toBe("?q=toner");
    expect(screen.getByRole("textbox", { name: "Supplier" })).toHaveValue("");
  });

  it("decide what is downloaded, which has nothing to do with words", async () => {
    const { user } = open("/search?supplier=quinn", () => ({ hits: [TONER], more: false }));
    await results();
    expect(screen.getByRole("link", { name: "Download as CSV" })).toHaveAttribute(
      "href",
      "/api/v1/records/export.csv?supplier=quinn",
    );
    await user.type(box(), "toner");
    await waitFor(() => expect(screen.queryByRole("link", { name: "Download as CSV" })).toBeNull());
  });
});

describe("when there is nothing to show", () => {
  it("suggests what else to try", async () => {
    open("/search?q=zeppelin", () => ({ hits: [], more: false }));
    expect(await screen.findByText("Nothing found for “zeppelin”")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Clear the filters" })).toBeNull();
  });

  it("says why and tries again when the server is down", async () => {
    let broken = true;
    const { user } = open("/search?q=toner", () =>
      broken
        ? problem(503, "unavailable", "The database can't be reached.")
        : { hits: [TONER], more: false },
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("The database can't be reached.");
    broken = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await results()).toBeVisible();
  });
});
