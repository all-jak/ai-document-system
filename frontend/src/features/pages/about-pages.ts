import type { PageSummary } from "@/lib/api/types";
import { listing } from "@/lib/format";

/** What is known about the pages of a file, for the map of its pages and the text above one. */

export type PageState = "read" | "look" | "failed" | "waiting";
export type Run = { state: PageState; first: number; last: number };

const FLAWS: Record<string, string> = {
  blurry: "blurry",
  low_contrast: "faint",
  low_resolution: "small",
};

export function stateOf(page: PageSummary | undefined): PageState {
  if (!page) return "waiting";
  if (page.error_code) return "failed";
  return page.hard_to_read ? "look" : "read";
}

export function aboutPage(page: PageSummary): string | null {
  if (page.source === "text") return "Digital text";
  if (page.source !== "ocr") return null;
  if (page.warnings.includes("blank")) return "A blank page";
  if (page.warnings.includes("illegible")) return "Scanned, but no text could be made out";
  // A percentage would mislead: at 97% every second name on a page was misread.
  if (!page.hard_to_read) return "Scanned, clearly legible";
  const flaws = page.warnings.map((warning) => FLAWS[warning]).filter((flaw) => flaw !== undefined);
  return `Scanned, hard to read${flaws.length ? `: it is ${listing(flaws)}` : ""}`;
}

/** Neighbouring pages in the same state, from the first page to the last. */
export function runsOf(pages: readonly PageSummary[], count: number): Run[] {
  const known = new Map(pages.map((page) => [page.number, page]));
  const runs: Run[] = [];
  for (let number = 1; number <= count; number++) {
    const state = stateOf(known.get(number));
    const last = runs.at(-1);
    if (last?.state === state) last.last = number;
    else runs.push({ state, first: number, last: number });
  }
  return runs;
}
