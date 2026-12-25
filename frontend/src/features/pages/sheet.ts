import type { Cell, PageSummary } from "@/lib/api/types";

/**
 * A sheet of a workbook. Long ones are stored in blocks of rows, each of which the API calls a
 * page. That is how they are loaded, and nothing that anybody should notice.
 */
export type Sheet = { name: string | null; rows: number; blocks: Block[] };
export type Block = { page: number; first: number; last: number };

/** Rows this far from what is on screen are loaded as well. */
const AHEAD = 60;

export function sheetsOf(pages: readonly PageSummary[]): Sheet[] {
  const sheets: Sheet[] = [];
  for (const { number, label, first_row, last_row } of pages) {
    const block = { page: number, first: first_row ?? 1, last: last_row ?? 0 };
    const before = sheets.at(-1);
    if (before && block.first > 1) {
      before.blocks.push(block);
      before.rows = block.last;
    } else {
      sheets.push({ name: label, rows: block.last, blocks: [block] });
    }
  }
  return sheets;
}

export function blockOf(sheet: Sheet, row: number): Block | undefined {
  return sheet.blocks.find(({ first, last }) => row >= first && row <= last);
}

/** The blocks to load for these rows, by the number of their page. */
export function blocksAround(sheet: Sheet, first: number, last: number): number[] {
  return sheet.blocks
    .filter((block) => block.last >= first - AHEAD && block.first <= last + AHEAD)
    .map((block) => block.page);
}

// --- Cells ----------------------------------------------------------------------

export type Grid = {
  /** Of the columns, in pixels. */
  widths: number[];
  text: (row: number, column: number) => string;
  isNumber: (row: number, column: number) => boolean;
};

const CHARACTER = 7.6;
const PADDING = 20;
const NUMBER = /^[-−(]?[\d.,'\s]*\d\)?%?$/;

export function cellAt(address: string): { row: number; column: number } | null {
  const match = /^([A-Z]+)(\d+)$/.exec(address);
  if (!match) return null;
  const [, letters = "", digits = ""] = match;
  const column = [...letters].reduce((sum, letter) => sum * 26 + letter.charCodeAt(0) - 64, 0);
  return { row: Number(digits) - 1, column: column - 1 };
}

export function columnName(column: number): string {
  let name = "";
  for (let left = column + 1; left > 0; left = Math.floor((left - 1) / 26)) {
    name = String.fromCharCode(65 + ((left - 1) % 26)) + name;
  }
  return name;
}

export function toGrid(cells: readonly Cell[]): Grid {
  const texts = new Map<string, string>();
  const longest: number[] = [];
  for (const [address, text] of cells) {
    const place = cellAt(address);
    if (!place) continue;
    texts.set(`${place.row}:${place.column}`, text);
    longest[place.column] = Math.max(longest[place.column] ?? 0, text.length);
  }
  const text = (row: number, column: number) => texts.get(`${row}:${column}`) ?? "";
  return {
    widths: Array.from(longest, (length = 0) =>
      Math.round(Math.min(300, Math.max(56, length * CHARACTER + PADDING))),
    ),
    text,
    isNumber: (row, column) => NUMBER.test(text(row, column)),
  };
}

/** Columns that are wide enough for all of these. They never shrink, so that nothing jumps. */
export function widest(now: number[], others: readonly (readonly number[])[]): number[] {
  const columns = Math.max(now.length, ...others.map((widths) => widths.length));
  const wide = Array.from({ length: columns }, (_, column) =>
    Math.max(...[now, ...others].map((widths) => widths[column] ?? 0)),
  );
  return wide.some((width, column) => width !== now[column]) ? wide : now;
}
