import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { pageQuery } from "@/lib/api/queries";
import type { Cell, FileKind, PageSummary } from "@/lib/api/types";
import { fakeApi, problem } from "../../../tests/api";
import { aPage } from "../../../tests/samples";
import { aMoment, show } from "../../../tests/show";
import type { Mark } from "./mark";
import { Viewer, type ViewerProps } from "./viewer";

const api = fakeApi();
const PATH = "/v1/documents/d1/pages";

const block = (number: number, label: string | null, first_row: number, last_row: number) =>
  aPage({ number, source: "sheet", label, first_row, last_row });

const LEDGER = [block(1, "Ledger", 1, 200), block(2, "Ledger", 201, 251), block(3, "Notes", 1, 2)];

/** Row by row the number of an invoice and its supplier. */
function cellsOf({ first_row, last_row }: PageSummary): Cell[] {
  const cells: Cell[] = [];
  for (let row = first_row ?? 1; row <= (last_row ?? 0); row++) {
    cells.push([`A${row}`, `INV-${row}`], [`B${row}`, "Acme Ltd"]);
  }
  return cells;
}

function open(
  kind: FileKind,
  pages: PageSummary[],
  props: Partial<ViewerProps> = {},
  content: Record<string, () => unknown> = {},
) {
  api.answer({ [`GET ${PATH}`]: () => pages });
  for (const page of pages) {
    api.answer({
      [`GET ${PATH}/${page.number}`]: () => ({
        ...page,
        width: 595,
        height: 842,
        words: [],
        cells: page.source === "sheet" ? cellsOf(page) : [],
      }),
    });
  }
  api.answer(content);
  const onPage = vi.fn();
  const { user, client } = show(
    <Viewer kind={kind} documentId="d1" page={1} pages={pages.length} onPage={onPage} {...props} />,
  );
  const loaded = () =>
    api.asked.flatMap(({ path }) => /pages\/(\d+)$/.exec(path)?.[1] ?? []).map(Number);
  return { user, client, onPage, loaded };
}

beforeEach(() => {
  // Without a height nothing would be on screen, and without more below there is no way to go.
  vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(560);
  vi.spyOn(Element.prototype, "scrollHeight", "get").mockReturnValue(10_000);
});

describe("a workbook", () => {
  it("shows a sheet as one, whatever blocks it is stored in", async () => {
    const { loaded } = open("spreadsheet", LEDGER);
    const table = await screen.findByRole("table", { name: "Ledger" });
    expect(await within(table).findByRole("cell", { name: "INV-1" })).toBeVisible();
    expect(table).toHaveAttribute("aria-rowcount", "252");
    expect(screen.getByRole("spinbutton", { name: "Sheet" })).toHaveValue(1);
    expect(screen.getByText("of 2")).toBeVisible();
    expect(screen.getByText("251 rows")).toBeVisible();
    // The rest isn't needed yet.
    expect(loaded()).toEqual([1]);
  });

  it("goes from sheet to sheet", async () => {
    const { user, onPage } = open("spreadsheet", LEDGER);
    await user.click(await screen.findByRole("button", { name: "Next sheet" }));
    expect(onPage).toHaveBeenCalledWith(3);
  });

  it("goes back to the beginning of the sheet before", async () => {
    const { user, onPage } = open("spreadsheet", LEDGER, { page: 3 });
    expect(await screen.findByRole("cell", { name: "INV-2" })).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Previous sheet" }));
    expect(onPage).toHaveBeenCalledWith(1);
  });

  it("opens at the cell that is marked", async () => {
    const total: Mark = {
      name: "total",
      label: "Total",
      look: "look",
      page: 2,
      box: null,
      cell: "B230",
    };
    open("spreadsheet", LEDGER, { page: 2, marks: [total], active: "total" });
    expect(await screen.findByRole("cell", { name: "INV-230" })).toBeVisible();
    expect(screen.queryByRole("cell", { name: "INV-1" })).toBeNull();
    expect(screen.getByRole("spinbutton", { name: "Sheet" })).toHaveValue(1);
  });

  it("frames the cell in question like a value on a page, whatever is wrong with it", async () => {
    const wrong = (name: string, cell: string): Mark => {
      return { name, label: name, look: "wrong", page: 1, box: null, cell };
    };
    const marks = [wrong("total", "A2"), wrong("subtotal", "A3")];
    open("spreadsheet", LEDGER, { marks, active: "total" });
    const chosen = await screen.findByRole("cell", { name: "INV-2" });
    expect(chosen).toHaveClass("bg-wrong-wash", "outline-ink-strong");
    expect(chosen).not.toHaveClass("outline-wrong");
    const other = screen.getByRole("cell", { name: "INV-3" });
    expect(other).toHaveClass("bg-wrong-wash", "outline-wrong");
    expect(other).not.toHaveClass("outline-ink-strong");
  });

  it("goes to the side as well, if the marked cell is there", async () => {
    vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(200);
    const total: Mark = {
      name: "total",
      label: "Total",
      look: "look",
      page: 1,
      box: null,
      cell: "B3",
    };
    open(
      "csv",
      [block(1, null, 1, 20)],
      { marks: [total], active: "total" },
      {
        [`GET ${PATH}/1`]: () => ({
          ...block(1, null, 1, 20),
          cells: [
            ["A3", "A supplier with a name so long that it needs all of the room"],
            ["B3", "1200.00"],
          ],
        }),
      },
    );
    expect(await screen.findByRole("cell", { name: "1200.00" })).toBeVisible();
    const itself = screen.getByRole("region", { name: "The sheet itself" });
    await waitFor(() => expect(itself.scrollLeft).toBeGreaterThan(100));
  });

  it("opens at the rows that an address leads to", async () => {
    open("spreadsheet", LEDGER, { page: 2 });
    expect(await screen.findByRole("cell", { name: "INV-201" })).toBeVisible();
  });

  it("fills a box in with the cell that was clicked", async () => {
    const onPick = vi.fn();
    const { user } = open("spreadsheet", LEDGER, { filling: "Invoice number", onPick });
    await user.click(await screen.findByRole("cell", { name: "INV-3" }));
    expect(onPick).toHaveBeenCalledWith("INV-3");
  });

  it("has no sheets to turn when it is a CSV file", async () => {
    open("csv", [block(1, null, 1, 200), block(2, null, 201, 251)]);
    expect(await screen.findByRole("cell", { name: "INV-1" })).toBeVisible();
    expect(screen.getByText("251 rows")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Next sheet" })).toBeNull();
    expect(screen.queryByRole("spinbutton")).toBeNull();
  });

  it("says when some rows can't be had, and tries again", async () => {
    let broken = true;
    const { user } = open(
      "csv",
      [block(1, null, 1, 20)],
      {},
      {
        [`GET ${PATH}/1`]: () =>
          broken
            ? problem(503, "unavailable", "The database can't be reached.")
            : { ...block(1, null, 1, 20), words: [], cells: cellsOf(block(1, null, 1, 20)) },
      },
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("The database can't be reached.");
    broken = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("cell", { name: "INV-1" })).toBeVisible();
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  });
});

/** As if the window left this much room for the page. */
function measured(width: number) {
  class Measured {
    private readonly tell: ResizeObserverCallback;
    constructor(tell: ResizeObserverCallback) {
      this.tell = tell;
    }
    observe(target: Element) {
      this.tell([{ target, contentRect: { width } } as ResizeObserverEntry], this);
    }
    unobserve() {}
    disconnect() {}
  }
  vi.stubGlobal("ResizeObserver", Measured);
}
afterEach(() => vi.unstubAllGlobals());

describe("how large a page is shown", () => {
  const total: Mark = {
    name: "total",
    label: "Total",
    look: "read",
    page: 1,
    box: [0.8, 0.5, 0.9, 0.52],
    cell: null,
  };
  const widthOf = async (page: number) =>
    (await screen.findByRole("img", { name: `Page ${page} as it was received` })).parentElement
      ?.style.width;

  it("is as large as fits", async () => {
    measured(390);
    open("pdf", [aPage()], { marks: [total] });
    expect(await widthOf(1)).toBe("350px");
    expect(screen.queryByRole("button", { name: "Fit the page to the window" })).toBeNull();
  });

  it("is twice that on a phone when a value is shown on it, with a way back", async () => {
    measured(390);
    const { user } = open("pdf", [aPage()], { marks: [total], active: "total" });
    expect(await widthOf(1)).toBe("700px");
    await user.click(screen.getByRole("button", { name: "Fit the page to the window" }));
    expect(await widthOf(1)).toBe("350px");
  });

  it("stays whole when the value is on another page, or there is room to read it", async () => {
    measured(390);
    open("pdf", [aPage()], { marks: [{ ...total, page: 2 }], active: "total" });
    expect(await widthOf(1)).toBe("350px");
    measured(800);
    open("pdf", [aPage()], { marks: [total], active: "total" });
    await waitFor(() => expect(screen.getAllByRole("img")).toHaveLength(2));
    expect(screen.getAllByRole("img")[1]?.parentElement?.style.width).toBe("760px");
  });
});

describe("the pages of something printed", () => {
  const pages = [1, 2, 3].map((number) => aPage({ number }));

  it("say so when a scan was hard to read", async () => {
    const faint = aPage({ source: "ocr", hard_to_read: true, warnings: ["low_contrast"] });
    open("pdf", [faint, aPage({ number: 2, source: "ocr" })]);
    expect(await screen.findByText("Scanned, hard to read: it is faint")).toBeVisible();
  });

  it("don't talk about a scan that is clear", async () => {
    measured(800);
    open("pdf", [aPage({ source: "ocr" })]);
    expect(await screen.findByRole("img")).toBeInTheDocument();
    expect(screen.queryByText(/Scanned/)).toBeNull();
  });

  it("can be looked at even if they couldn't be read", async () => {
    measured(800);
    open("pdf", [aPage({ error_code: "unreadable", error_message: "It took too long." })]);
    expect(await screen.findByText("This page couldn’t be read: It took too long.")).toBeVisible();
    expect(screen.getByRole("img", { name: "Page 1 as it was received" })).toBeInTheDocument();
  });

  it("have no picture when they are damaged, and no empty sheet in its place", async () => {
    measured(800);
    open("pdf", [aPage({ error_code: "corrupt_page", error_message: "Page 1 is damaged." })]);
    expect(await screen.findByText("This page couldn’t be read: Page 1 is damaged.")).toBeVisible();
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("stay when they can't be fetched again", async () => {
    measured(800);
    const { client } = open("pdf", [aPage()]);
    await screen.findByRole("img");
    const fails = () => problem(503, "not_ready", "The database can’t be reached.");
    api.answer({ [`GET ${PATH}/1`]: fails });
    await act(() => client.invalidateQueries());
    await aMoment();
    expect(client.getQueryState(pageQuery("d1", 1).queryKey)?.status).toBe("error");
    expect(screen.getByRole("img")).toBeInTheDocument();
    expect(screen.queryByText(/can’t be reached/)).toBeNull();
  });

  it("fill a box in with a word that is clicked with the main button", async () => {
    measured(800);
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue(
      new DOMRect(0, 0, 100, 100),
    );
    Object.assign(Element.prototype, { setPointerCapture: () => {} });
    const onPick = vi.fn();
    const words = [["1,200.00", 0.5, 0.5, 0.7, 0.55]];
    open(
      "pdf",
      [aPage()],
      { filling: "Total", onPick },
      { [`GET ${PATH}/1`]: () => ({ ...aPage(), width: 595, height: 842, words, cells: [] }) },
    );
    const picture = await screen.findByRole("img");
    const surface = picture.parentElement?.lastElementChild as Element;
    const at = { clientX: 60, clientY: 52, pointerType: "mouse" };
    for (const button of [1, 2]) {
      fireEvent.pointerDown(surface, { ...at, button });
      fireEvent.pointerUp(surface, { ...at, button });
    }
    expect(onPick).not.toHaveBeenCalled();
    fireEvent.pointerDown(surface, { ...at, button: 0 });
    fireEvent.pointerUp(surface, { ...at, button: 0 });
    expect(onPick).toHaveBeenCalledExactlyOnceWith("1,200.00");
  });

  it("are turned with Alt and an arrow as well", async () => {
    const { user, onPage } = open("pdf", pages, { page: 2 });
    await user.keyboard("{Alt>}{ArrowDown}{/Alt}");
    expect(onPage).toHaveBeenLastCalledWith(3);
    await user.keyboard("{Alt>}{ArrowUp}{/Alt}");
    expect(onPage).toHaveBeenLastCalledWith(1);
  });

  it("end at the last one", async () => {
    const { user, onPage } = open("pdf", pages, { page: 3 });
    expect(screen.getByRole("button", { name: "Next page" })).toBeDisabled();
    await user.keyboard("{Alt>}{ArrowDown}{/Alt}");
    expect(onPage).not.toHaveBeenCalled();
  });
});
