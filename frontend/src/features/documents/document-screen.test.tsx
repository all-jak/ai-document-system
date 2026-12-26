import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { invoiceKey } from "@/lib/api/queries";
import type { DocumentDetail, Invoice, Role } from "@/lib/api/types";
import { fakeApi, problem } from "../../../tests/api";
import { clock } from "../../../tests/clock";
import { router } from "../../../tests/navigation";
import { aDocument, anInvoice, anIssue, aPage, aRow } from "../../../tests/samples";
import { aMoment, show } from "../../../tests/show";
import { DocumentScreen } from "./document-screen";

vi.mock("next/navigation", () => import("../../../tests/navigation"));
vi.mock("next/link", () => import("../../../tests/link"));

const api = fakeApi();
const NO_COPIES = { waiting: 0, set_aside: 0, document_id: null, filename: null };

function open(
  change: Partial<DocumentDetail> = {},
  { role = "reviewer" as Role, invoices = [aRow()] as Invoice[], query = "" } = {},
) {
  history.replaceState(null, "", `/${query}`);
  const document: DocumentDetail = { ...aDocument(), issues: [], copies: NO_COPIES, ...change };
  const path = `/v1/documents/${document.id}`;
  api.answer({
    [`GET ${path}`]: () => document,
    [`GET ${path}/records`]: () => ({ items: invoices, more: false }),
    [`GET ${path}/pages`]: () => [1, 2, 3].map((number) => aPage({ number })),
    [`GET ${path}/events`]: () => [
      {
        id: 1,
        run: 1,
        stage: "upload",
        level: "info",
        message: "Uploaded",
        created_at: "2026-05-20T10:00:00Z",
        user: "Robin",
      },
    ],
    [`POST ${path}/reprocess`]: () => ({ ...document, status: "queued" }),
    [`DELETE ${path}`]: () => new Response(null, { status: 204 }),
  });
  const { user, client } = show(<DocumentScreen id={document.id} />, role);
  const sent = (method: string, end = "") =>
    api.asked.filter((one) => one.method === method && one.path === path + end);
  return { path, sent, user, client };
}

const heading = () => screen.findByRole("heading", { level: 1 });

describe("a file", () => {
  it("shows what it is and which invoices are in it", async () => {
    open();
    expect(await heading()).toHaveTextContent("march.pdf");
    const link = await screen.findByRole("link", { name: "INV-7" });
    expect(link).toHaveAttribute("href", `/review/${aRow().id}`);
    expect(screen.getByRole("cell", { name: "Acme Ltd" })).toBeVisible();
  });

  it("says why it couldn't be read, and tries again", async () => {
    const { user, sent } = open(
      {
        status: "failed",
        error_code: "corrupt_file",
        error_message: "The PDF is damaged and can't be opened.",
        records: 0,
      },
      { invoices: [] },
    );
    expect(await screen.findByText(/is damaged and can't be opened/)).toBeVisible();
    // Starting over would be the same thing under another name.
    expect(screen.queryByRole("button", { name: "Read again" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(sent("POST", "/reprocess")).toHaveLength(1));
    expect(sent("POST", "/reprocess")[0]?.body).toMatchObject({ scope: "failed" });
  });

  it("says so if it can't be tried again, and why", async () => {
    const { user, path } = open({ status: "failed", error_message: "The PDF is damaged." });
    api.answer({
      [`POST ${path}/reprocess`]: () =>
        problem(409, "still_processing", "This file is being read at the moment."),
    });
    await user.click(await screen.findByRole("button", { name: "Try again" }));
    expect(
      (await screen.findAllByText("This file is being read at the moment."))[0],
    ).toBeInTheDocument();
  });

  it("starts over only after asking, and says when somebody's work would be lost", async () => {
    const { user, path, sent } = open();
    api.answer({
      [`POST ${path}/reprocess`]: ({ body }) =>
        (body as { discard_reviews?: boolean }).discard_reviews
          ? { ...aDocument(), issues: [], status: "queued" }
          : problem(409, "reviewed_records", "2 invoices in this document were already corrected."),
    });
    await heading();
    await user.click(screen.getByRole("button", { name: "Read again" }));
    const dialog = within(await screen.findByRole("alertdialog"));
    expect(sent("POST", "/reprocess")).toHaveLength(0);

    await user.click(dialog.getByRole("button", { name: "Read again" }));
    expect(await dialog.findByText(/2 invoices in this document were already/)).toBeVisible();

    await user.click(dialog.getByRole("button", { name: "Discard and read again" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(sent("POST", "/reprocess")[1]?.body).toEqual({ scope: "all", discard_reviews: true });
  });

  it("isn't started over by a second press before the question can have been read", async () => {
    const { user, path, sent } = open();
    api.answer({
      [`POST ${path}/reprocess`]: () => problem(409, "reviewed_records", "2 were corrected."),
    });
    await heading();
    await user.click(screen.getByRole("button", { name: "Read again" }));
    const dialog = within(await screen.findByRole("alertdialog"));
    await user.click(dialog.getByRole("button", { name: "Read again" }));
    const discard = await dialog.findByRole("button", { name: "Discard and read again" });
    expect(dialog.getByRole("button", { name: "Cancel" })).toHaveFocus();

    clock.hurried = true;
    await user.click(discard);
    expect(discard).toBeEnabled();
    expect(sent("POST", "/reprocess")).toHaveLength(1);
  });

  it("can be compared with another file, by those who may start a cross-check", async () => {
    open();
    const link = await screen.findByRole("link", { name: "Cross-check" });
    expect(link).toHaveAttribute("href", `/cross-check?check=${aDocument().id}`);
  });

  it.each([
    ["it has no invoices", { records: 0 }, "reviewer"],
    ["it is still being read", { status: "processing" }, "reviewer"],
    ["the person may only look", {}, "viewer"],
  ] as const)("can't be compared while %s", async (_, change, role) => {
    open(change, { role });
    await heading();
    await screen.findByRole("link", { name: "Download" });
    expect(screen.queryByRole("link", { name: "Cross-check" })).toBeNull();
  });

  it("can be deleted by an administrator only", async () => {
    open();
    await heading();
    expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();
  });

  it("is gone after it was deleted, and the inbox is next", async () => {
    const { user, sent } = open({}, { role: "admin" });
    await heading();
    await user.click(screen.getByRole("button", { name: "Delete" }));
    const dialog = within(await screen.findByRole("alertdialog"));
    await user.click(dialog.getByRole("button", { name: "Delete this file" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/"));
    expect(sent("DELETE")).toHaveLength(1);
    expect(dialog.getByRole("button", { name: "Delete this file" })).toBeDisabled();
  });
});

describe("a problem with the file as a whole", () => {
  const issue = anIssue({
    id: "i1",
    code: "unreadable_pages",
    severity: "error",
    message: "Page 3 could not be read and is missing from the results.",
  });

  it("can only be accepted when trying again would change nothing", async () => {
    const message =
      "Page 3 could be read this time, but its invoice was left as it is, because somebody had worked on it. Compare it with the page.";
    open({ issues: [{ ...issue, code: "read_later", severity: "warning", message }] });
    expect(await screen.findByText(message)).toBeVisible();
    expect(screen.getByRole("button", { name: "Accept" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("leads to a page on which nothing could be made out, as often as somebody asks", async () => {
    const message = "Page 2 has something on it, but no text could be made out. Look at the page.";
    const { user } = open({
      issues: [{ ...issue, code: "illegible_pages", severity: "warning", message, actual: "2" }],
    });
    await screen.findByText(message);
    // It would be read in the same way again.
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    const look = screen.getByRole("button", { name: "Look at the page" });
    await user.click(look);
    const shown = await screen.findByRole("spinbutton", { name: "Page" });
    expect(shown).toHaveValue(2);
    await waitFor(() => expect(location.search).toBe("?view=pages&page=2"));

    await user.click(screen.getByRole("button", { name: "Next page" }));
    expect(shown).toHaveValue(3);
    await user.click(look);
    expect(shown).toHaveValue(2);

    await user.click(screen.getByRole("tab", { name: /Invoices/ }));
    await user.click(screen.getByRole("tab", { name: /Pages/ }));
    expect(await screen.findByRole("spinbutton", { name: "Page" })).toHaveValue(1);
  });

  it("leads to the first of several pages", async () => {
    const message = "Pages 2–3 have something on them, but no text could be made out.";
    const { user } = open({
      issues: [{ ...issue, code: "illegible_pages", message, actual: "2–3" }],
    });
    await user.click(await screen.findByRole("button", { name: "Look at the pages" }));
    expect(await screen.findByRole("spinbutton", { name: "Page" })).toHaveValue(2);
  });

  it("doesn't take the next one along with the second half of a double click", async () => {
    const another = { ...issue, id: "i2", message: "Page 9 could not be read." };
    const { user, path, sent } = open({ issues: [issue, another] });
    let left = [issue, another];
    api.answer({
      [`GET ${path}`]: () => ({ ...aDocument(), issues: left, copies: NO_COPIES }),
      [`POST ${path}/issues/i1/dismiss`]: () => {
        left = [another];
        return new Response(null, { status: 204 });
      },
    });
    await user.click((await screen.findAllByRole("button", { name: "Accept" }))[0] as HTMLElement);
    await waitFor(() => expect(screen.queryByText(issue.message)).toBeNull());
    // It has moved to where the first one was, and the keyboard goes on from there as well.
    const next = screen.getByRole("button", { name: "Accept" });
    expect(screen.getAllByRole("button", { name: "Try again" })[0]).toHaveFocus();
    clock.hurried = true;
    await user.click(next);
    await aMoment();
    expect(sent("POST", "/issues/i2/dismiss")).toHaveLength(0);
  });

  it("can be accepted", async () => {
    const { user, path, sent } = open({ issues: [issue] });
    api.answer({
      [`POST ${path}/issues/i1/dismiss`]: () => new Response(null, { status: 204 }),
    });
    expect(await screen.findByText(issue.message)).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Accept" }));
    await waitFor(() => expect(sent("POST", "/issues/i1/dismiss")).toHaveLength(1));
  });

  it("isn't shown any more once it was accepted", async () => {
    open({ issues: [{ ...issue, dismissed: true }] });
    await heading();
    expect(screen.queryByText(issue.message)).toBeNull();
  });

  it("is a reason to look when a page was hard to read, as it is among the pages", async () => {
    const message = "Page 2 was hard to read. Compare what was found with the page.";
    open({ issues: [{ ...issue, code: "poor_scan", severity: "info", message }] });
    const problem = (await screen.findByText(message)).closest("li");
    expect(problem?.querySelector("svg")).toHaveClass("lucide-highlighter");
  });

  it("only shows what is wrong to somebody who may not change anything", async () => {
    open({ issues: [issue] }, { role: "viewer" });
    expect(await screen.findByText(issue.message)).toBeVisible();
    for (const name of ["Accept", "Read again", "Delete"]) {
      expect(screen.queryByRole("button", { name })).toBeNull();
    }
  });
});

describe("a file without an invoice", () => {
  it("lets somebody type one in for a page", async () => {
    const { user, path, sent } = open(
      {
        records: 0,
        page_count: 1,
        issues: [
          anIssue({ code: "no_invoice_found", message: "No invoice was found in this document." }),
        ],
      },
      { invoices: [] },
    );
    api.answer({ [`POST ${path}/records`]: () => ({ id: "new-one" }) });
    await user.click(await screen.findByRole("button", { name: "Type one in" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/review/new-one"));
    expect(sent("POST", "/records")[0]?.body).toEqual({ first_page: 1 });
    // Until that invoice is on screen, a second press would make a second one.
    expect(screen.getByRole("button", { name: "Type one in" })).toBeDisabled();
  });
});

describe("the tabs", () => {
  it("open on the pages when the address names one", async () => {
    open({}, { query: "?page=2" });
    expect(await screen.findByRole("tab", { name: /Pages/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(await screen.findByText("of 3")).toBeVisible();
    expect(screen.getByRole("spinbutton", { name: "Page" })).toHaveValue(2);
  });

  it("remember which one was open in the address", async () => {
    const { user } = open();
    await heading();
    await user.click(screen.getByRole("tab", { name: /Pages/ }));
    expect(location.search).toBe("?view=pages");
    await user.click(screen.getByRole("tab", { name: /Invoices/ }));
    expect(location.search).toBe("");
  });

  it("show the history", async () => {
    const { user } = open();
    await heading();
    await user.click(screen.getByRole("tab", { name: "History" }));
    expect(await screen.findByText("Uploaded")).toBeVisible();
  });
});

describe("the invoices in a file", () => {
  const several = [
    aRow({ id: "r1", invoice_number: "A-1", review_status: "needs_review" }),
    aRow({ id: "r2", invoice_number: null, first_page: 2, last_page: 3 }),
  ];

  it("are listed with their pages, also those without a number", async () => {
    open({ records: 2, waiting: 1 }, { invoices: several });
    expect(await screen.findByRole("link", { name: "A-1" })).toHaveAttribute("href", "/review/r1");
    expect(screen.getByRole("link", { name: "Without a number" })).toBeVisible();
    expect(screen.getByRole("cell", { name: "2–3" })).toBeVisible();
  });

  it("are never said to be missing while the list is out of date", async () => {
    open({ records: 39 }, { invoices: [] });
    await heading();
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Loading invoices"));
    await waitFor(() => expect(api.asked.some(({ path }) => path.endsWith("/records"))).toBe(true));
    expect(screen.queryByText(/No invoice was found/)).toBeNull();
  });

  it("never seem to be all when the rest couldn't be loaded", async () => {
    const { user, path } = open({ records: 3 });
    let broken = true;
    api.answer({
      [`GET ${path}/records`]: ({ query }) => {
        if (!query.includes("offset=2")) return { items: several, more: true };
        if (broken) return problem(503, "busy", "The server is busy.");
        return { items: [aRow({ id: "r3", invoice_number: "A-3" })], more: false };
      },
    });
    await screen.findByRole("link", { name: "A-1" });
    expect(await screen.findByRole("alert")).toHaveTextContent("The server is busy.");
    expect(screen.getByRole("link", { name: "A-1" })).toBeVisible();
    broken = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("link", { name: "A-3" })).toBeVisible();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("can be narrowed to those that need a look", async () => {
    const { user, sent } = open({ records: 2, waiting: 1 }, { invoices: several });
    await user.click(await screen.findByRole("button", { name: /Needs review/ }));
    await waitFor(() => {
      expect(sent("GET", "/records").at(-1)?.query).toContain("status=needs_review");
    });
    expect(location.search).toBe("?status=needs_review");
  });
});

describe("the pages of a file", () => {
  const content = (number: number) => ({
    ...aPage({ number }),
    width: 595,
    height: 842,
    words: [],
    cells: [],
  });

  it("can be reached by their number", async () => {
    const { user, path, sent } = open({}, { query: "?view=pages" });
    api.answer({
      [`GET ${path}/pages/1`]: () => content(1),
      [`GET ${path}/pages/3`]: () => content(3),
    });
    const box = await screen.findByRole("spinbutton", { name: "Page" });
    await user.clear(box);
    await user.type(box, "3{Enter}");
    expect(box).toHaveValue(3);
    await waitFor(() => expect(sent("GET", "/pages/3")).not.toHaveLength(0));
    await waitFor(() => expect(location.search).toBe("?view=pages&page=3"));
  });

  it("never lead past the last one", async () => {
    const { user } = open({}, { query: "?view=pages" });
    const box = await screen.findByRole("spinbutton", { name: "Page" });
    await user.clear(box);
    await user.type(box, "70{Enter}");
    expect(box).toHaveValue(3);
  });

  it("say which invoice is on them", async () => {
    const { sent } = open({}, { query: "?page=2" });
    const place = within(await screen.findByRole("region", { name: "On this page" }));
    expect(await place.findByRole("link", { name: /INV-7/ })).toHaveAttribute(
      "href",
      `/review/${aRow().id}`,
    );
    expect(sent("GET", "/records").at(-1)?.query).toContain("page_from=2&page_to=2");
  });

  it("let somebody type in an invoice that was missed", async () => {
    const { user, path, sent } = open({}, { query: "?page=2", invoices: [] });
    api.answer({ [`POST ${path}/records`]: () => ({ id: "new-one" }) });
    await user.click(await screen.findByRole("button", { name: "Type one in" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/review/new-one"));
    expect(sent("POST", "/records")[0]?.body).toEqual({ first_page: 2 });
    expect(screen.getByRole("button", { name: "Type one in" })).toBeDisabled();
  });

  it.each([
    ["where another one ends", aRow({ first_page: 1, last_page: 2 })],
    ["beside another one", aRow({ first_page: 2, last_page: 2 })],
  ])("let somebody type in a second one %s", async (_, first) => {
    const { user, path, sent } = open({}, { query: "?page=2", invoices: [first] });
    api.answer({ [`POST ${path}/records`]: () => ({ id: "new-one" }) });
    const place = within(await screen.findByRole("region", { name: "On this page" }));
    expect(await place.findByRole("link", { name: /INV-7/ })).toBeVisible();
    await user.click(place.getByRole("button", { name: "Type in another one" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/review/new-one"));
    expect(sent("POST", "/records")[0]?.body).toEqual({ first_page: 2 });
  });

  it("are listed when they couldn't be read", async () => {
    const { user, path } = open({ pages_failed: 1 }, { query: "?view=pages" });
    api.answer({
      [`GET ${path}/pages`]: () => [
        aPage({ number: 1 }),
        aPage({ number: 2, source: "ocr", hard_to_read: true }),
        aPage({ number: 3, error_code: "damaged_page", error_message: "The page is damaged." }),
      ],
    });
    const failed = within(await screen.findByRole("group", { name: "Couldn’t be read" }));
    await user.click(failed.getByRole("button", { name: "Page 3" }));
    expect(screen.getByRole("spinbutton", { name: "Page" })).toHaveValue(3);
    const doubtful = within(screen.getByRole("group", { name: "Worth a look" }));
    expect(doubtful.getByRole("button", { name: "Page 2" })).toBeVisible();
  });
});

describe("a workbook", () => {
  /** The first sheet is so long that it is stored in two blocks. */
  const blocks = [
    aPage({ number: 1, source: "sheet", label: "Ledger", first_row: 1, last_row: 200 }),
    aPage({ number: 2, source: "sheet", label: "Ledger", first_row: 201, last_row: 320 }),
    aPage({ number: 3, source: "sheet", label: "Notes", first_row: 1, last_row: 8 }),
  ];

  it("has sheets with names instead of pages with numbers", async () => {
    const { user, path, sent } = open({ kind: "spreadsheet" }, { query: "?view=pages" });
    api.answer({ [`GET ${path}/pages`]: () => blocks });
    const sheets = within(await screen.findByRole("region", { name: "All sheets" }));
    const [first, second] = await sheets.findAllByRole("button");
    expect(first).toHaveTextContent("Ledger");
    expect(second).toHaveTextContent("Notes");
    expect(sheets.getAllByRole("button")).toHaveLength(2);
    await waitFor(() =>
      expect(sent("GET", "/records").at(-1)?.query).toContain("page_from=1&page_to=2"),
    );

    await user.click(second as HTMLElement);
    expect(screen.getByRole("spinbutton", { name: "Sheet" })).toHaveValue(2);
    await waitFor(() =>
      expect(sent("GET", "/records").at(-1)?.query).toContain("page_from=3&page_to=3"),
    );
    await waitFor(() => expect(location.search).toBe("?view=pages&page=3"));
  });

  it("lists its invoices with their rows", async () => {
    const entries = [
      aRow({ id: "r1", invoice_number: "A-1", sheet: "Ledger", row: 2 }),
      aRow({ id: "r2", invoice_number: "A-2", first_page: 2, sheet: "Ledger", row: 1409 }),
    ];
    const { path } = open({ kind: "spreadsheet", records: 2 }, { invoices: entries });
    api.answer({ [`GET ${path}/pages`]: () => blocks });
    expect(await screen.findByRole("columnheader", { name: "Row" })).toBeVisible();
    expect(screen.getByRole("cell", { name: "1409" })).toBeVisible();
    expect(screen.queryByRole("columnheader", { name: "Page" })).toBeNull();
    // Which sheet it is only matters when there are several.
    expect(await screen.findByRole("columnheader", { name: "Sheet" })).toBeVisible();
    expect(screen.getAllByRole("cell", { name: "Ledger" })).toHaveLength(2);
  });

  it("doesn't mention sheets when it is a CSV file", async () => {
    const { path } = open({ kind: "csv", records: 1 }, { invoices: [aRow({ row: 2 })] });
    api.answer({
      [`GET ${path}/pages`]: () => [
        aPage({ number: 1, source: "sheet", first_row: 1, last_row: 40 }),
      ],
    });
    expect(await screen.findByRole("columnheader", { name: "Row" })).toBeVisible();
    expect(screen.queryByRole("columnheader", { name: "Sheet" })).toBeNull();
    expect(screen.getByRole("tab", { name: "Content" })).toBeVisible();
  });
});

describe("a file whose invoices came before", () => {
  const ours = { document_id: "d9", filename: "ours.pdf" };

  /** What is decided about the copies is remembered, as the server does it. */
  function openCopies(
    copies: DocumentDetail["copies"],
    change: Partial<DocumentDetail> = {},
    options?: Parameters<typeof open>[1],
  ) {
    let file: DocumentDetail = {
      ...aDocument({ records: 11, status: "needs_review", ...change }),
      issues: [],
      copies,
    };
    const opened = open(file, options);
    api.answer({
      [`GET ${opened.path}`]: () => file,
      [`POST ${opened.path}/copies`]: ({ body }) => {
        const all = copies.waiting + copies.set_aside;
        const isReopened = (body as { decision: string }).decision === "open";
        const [waiting, set_aside] = isReopened ? [all, 0] : [0, all];
        file = { ...file, copies: { ...copies, waiting, set_aside } };
        return file;
      },
    });
    return { ...opened, decisions: () => opened.sent("POST", "/copies").map(({ body }) => body) };
  }

  it("offers to compare both files, or to set all copies aside", async () => {
    const { user, decisions } = openCopies({ waiting: 11, set_aside: 0, ...ours });
    expect(
      await screen.findByText("All 11 invoices were already received in ours.pdf."),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: "Cross-check both" })).toHaveAttribute(
      "href",
      `/cross-check?check=d9&against=${aDocument().id}`,
    );
    await user.click(screen.getByRole("button", { name: "Set aside all 11" }));
    expect(
      await screen.findByText(
        "11 invoices are set aside, as copies of those in ours.pdf. A cross-check still compares them.",
      ),
    ).toBeVisible();
    expect(decisions()).toEqual([{ decision: "rejected" }]);
    expect(screen.queryByText(/already received/)).toBeNull();
  });

  it("offers to take that back", async () => {
    const { user, decisions } = openCopies(
      { waiting: 0, set_aside: 11, ...ours },
      { status: "completed" },
    );
    await user.click(await screen.findByRole("button", { name: "Reopen all 11" }));
    expect(await screen.findByRole("button", { name: "Set aside all 11" })).toBeVisible();
    expect(decisions()).toEqual([{ decision: "open" }]);
  });

  it("doesn't take it back with the second half of a double click", async () => {
    const { user, decisions } = openCopies({ waiting: 11, set_aside: 0, ...ours });
    await user.click(await screen.findByRole("button", { name: "Set aside all 11" }));
    const reopen = await screen.findByRole("button", { name: "Reopen all 11" });
    // The keyboard goes on from here, instead of from the top of the page.
    expect(reopen).toHaveFocus();
    clock.hurried = true;
    await user.click(reopen);
    await aMoment();
    expect(decisions()).toEqual([{ decision: "rejected" }]);
    clock.hurried = false;
    await user.click(reopen);
    await waitFor(() => expect(decisions()).toHaveLength(2));
  });

  it("asks again for the invoices that were looked at before", async () => {
    const { user, client } = openCopies({ waiting: 2, set_aside: 0, ...ours }, { records: 2 });
    client.setQueryData(invoiceKey("r1"), anInvoice({ id: "r1" }));
    expect(await screen.findByText(/^Both invoices were already received/)).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Set aside both" }));
    await screen.findByRole("button", { name: "Reopen both" });
    expect(client.getQueryState(invoiceKey("r1"))?.isInvalidated).toBe(true);
  });

  it("names no file if the originals are in several", async () => {
    openCopies({ waiting: 4, set_aside: 0, document_id: null, filename: null });
    expect(
      await screen.findByText("4 of these invoices were already received in other files."),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "Set aside all 4" })).toBeVisible();
    expect(screen.queryByRole("link", { name: "Cross-check both" })).toBeNull();
  });

  it("says why they can't be set aside", async () => {
    const { user, path } = openCopies({ waiting: 11, set_aside: 0, ...ours });
    api.answer({
      [`POST ${path}/copies`]: () => problem(409, "still_processing", "It is being read again."),
    });
    await user.click(await screen.findByRole("button", { name: "Set aside all 11" }));
    expect((await screen.findAllByText("It is being read again."))[0]).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Set aside all 11" })).toBeEnabled();
  });

  it.each([
    ["only one invoice came before, which says so itself", { waiting: 1, set_aside: 0 }, {}],
    [
      "the file is being read again",
      { waiting: 11, set_aside: 0 },
      { status: "processing" as const },
    ],
  ])("says nothing if %s", async (_, copies, change) => {
    openCopies({ ...copies, ...ours }, change);
    await heading();
    await screen.findByRole("link", { name: "Download" });
    expect(screen.queryByText(/already received/)).toBeNull();
  });

  it("only says so to somebody who may not change anything", async () => {
    openCopies({ waiting: 11, set_aside: 0, ...ours }, {}, { role: "viewer" });
    expect(await screen.findByText(/were already received in ours\.pdf/)).toBeVisible();
    expect(screen.queryByRole("button", { name: /^Set aside all/ })).toBeNull();
    expect(screen.queryByRole("link", { name: "Cross-check both" })).toBeNull();
  });
});
