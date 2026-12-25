import type { PageState, Run } from "@/features/pages/about-pages";

/** Where each page's mark is on the map: small upright sheets, row by row. */

const WIDTH = 9;
const HEIGHT = 12;
const GAP = 4;

export const MARK = { width: WIDTH, height: HEIGHT };

/** How many marks fit side by side. */
export function columnsIn(width: number): number {
  return Math.max(1, Math.floor((width + GAP) / (WIDTH + GAP)));
}

export function heightOf(count: number, columns: number): number {
  return Math.ceil(count / columns) * (HEIGHT + GAP) - GAP;
}

export function placeOf(page: number, columns: number): { x: number; y: number } {
  const index = page - 1;
  return {
    x: (index % columns) * (WIDTH + GAP),
    y: Math.floor(index / columns) * (HEIGHT + GAP),
  };
}

export function pageAt(x: number, y: number, columns: number, count: number): number | null {
  const column = Math.floor(x / (WIDTH + GAP));
  const row = Math.floor(y / (HEIGHT + GAP));
  if (column < 0 || column >= columns || row < 0) return null;
  const page = row * columns + column + 1;
  return page <= count ? page : null;
}

/** One shape for all pages in the same state, so that a thousand pages are four elements. */
export function drawMarks(runs: readonly Run[], columns: number): Record<PageState, string> {
  const shapes: Record<PageState, string> = { read: "", look: "", failed: "", waiting: "" };
  for (const { state, first, last } of runs) {
    for (let page = first; page <= last; page++) {
      const { x, y } = placeOf(page, columns);
      shapes[state] += `M${x} ${y}h${WIDTH}v${HEIGHT}h-${WIDTH}z`;
    }
  }
  return shapes;
}
