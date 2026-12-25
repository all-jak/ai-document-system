import { describe, expect, it } from "vitest";
import { aPage } from "../../../tests/samples";
import { blocksAround, cellAt, columnName, sheetsOf, toGrid, widest } from "./sheet";

describe("a sheet of a workbook", () => {
  it("names columns the way a spreadsheet does", () => {
    expect([0, 25, 26, 27, 701, 702].map(columnName)).toEqual(["A", "Z", "AA", "AB", "ZZ", "AAA"]);
  });

  it("finds a cell by its address", () => {
    expect(cellAt("A1")).toEqual({ row: 0, column: 0 });
    expect(cellAt("AB12")).toEqual({ row: 11, column: 27 });
    expect(cellAt("nonsense")).toBeNull();
  });

  it("puts cells into rows and columns, with room for long texts", () => {
    const grid = toGrid([
      ["A1", "Ledger"],
      ["C3", "A supplier with quite a long name indeed"],
      ["A3", "7"],
    ]);
    expect(grid.widths).toHaveLength(3);
    expect(grid.text(2, 0)).toBe("7");
    expect(grid.text(1, 1)).toBe("");
    expect(grid.widths[2]).toBeGreaterThan(grid.widths[0] as number);
  });

  it("knows which cells are numbers, because those go to the right", () => {
    const grid = toGrid([
      ["A1", "1,200.50"],
      ["B1", "INV-7"],
      ["C1", "2026-01-08"],
      ["D1", "-3"],
    ]);
    expect([0, 1, 2, 3].map((column) => grid.isNumber(0, column))).toEqual([
      true,
      false,
      false,
      true,
    ]);
  });
});

/** A long sheet is stored in blocks, which only the program needs to know about. */
const block = (number: number, label: string | null, first_row: number, last_row: number) =>
  aPage({ number, source: "sheet", label, first_row, last_row });

describe("the sheets of a workbook", () => {
  it("are put together from the blocks they are stored in", () => {
    const blocks = [
      block(1, "Ledger", 1, 200),
      block(2, "Ledger", 201, 251),
      block(3, "May", 1, 4),
    ];
    expect(sheetsOf(blocks)).toEqual([
      {
        name: "Ledger",
        rows: 251,
        blocks: [
          { page: 1, first: 1, last: 200 },
          { page: 2, first: 201, last: 251 },
        ],
      },
      { name: "May", rows: 4, blocks: [{ page: 3, first: 1, last: 4 }] },
    ]);
  });

  it("have no name in a CSV file", () => {
    expect(sheetsOf([block(1, null, 1, 200), block(2, null, 201, 300)])).toMatchObject([
      { name: null, rows: 300 },
    ]);
  });

  it("are loaded around the rows on screen", () => {
    const blocks = [1, 2, 3, 4, 5].map((n) => block(n, "Ledger", n * 200 - 199, n * 200));
    const [sheet] = sheetsOf(blocks);
    if (!sheet) throw new Error("There should be a sheet.");
    expect(blocksAround(sheet, 1, 30)).toEqual([1]);
    expect(blocksAround(sheet, 130, 160)).toEqual([1, 2]);
    expect(blocksAround(sheet, 401, 430)).toEqual([2, 3]);
    expect(blocksAround(sheet, 990, 1000)).toEqual([5]);
  });
});

describe("the columns of a sheet", () => {
  it("only grow while more of it is loaded", () => {
    expect(
      widest(
        [80, 120],
        [
          [60, 200],
          [90, 100, 56],
        ],
      ),
    ).toEqual([90, 200, 56]);
  });

  it("stay the very same when nothing got wider", () => {
    const now = [80, 120];
    expect(widest(now, [[80, 70]])).toBe(now);
  });
});
