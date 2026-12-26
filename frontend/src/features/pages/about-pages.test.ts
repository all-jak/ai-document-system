import { describe, expect, it } from "vitest";
import { aPage } from "../../../tests/samples";
import { aboutPage, runsOf, stateOf } from "./about-pages";

describe("the state of a page", () => {
  it("is waiting until something is known about it", () => {
    expect(stateOf(undefined)).toBe("waiting");
  });

  it("is failed when it couldn't be read", () => {
    expect(stateOf(aPage({ error_code: "page_unreadable", error_message: "No." }))).toBe("failed");
  });

  it("needs a look when it was hard to read", () => {
    expect(stateOf(aPage({ source: "ocr", ocr_confidence: 0.97, hard_to_read: true }))).toBe(
      "look",
    );
  });

  it("is read otherwise, even if the scan isn't a good one", () => {
    expect(stateOf(aPage())).toBe("read");
    expect(stateOf(aPage({ source: "ocr", ocr_confidence: 0.99, warnings: ["blurry"] }))).toBe(
      "read",
    );
  });
});

describe("pages in words", () => {
  it("says where the text comes from", () => {
    expect(aboutPage(aPage())).toBe("Digital text");
    expect(aboutPage(aPage({ source: "ocr", ocr_confidence: 0.99, warnings: ["blurry"] }))).toBe(
      "Scanned, clearly legible",
    );
    expect(aboutPage(aPage({ source: "ocr", ocr_confidence: 0, warnings: ["blank"] }))).toBe(
      "A blank page",
    );
  });

  it("tells a page that can't be read from an empty one", () => {
    const page = aPage({ source: "ocr", ocr_confidence: 0.4, hard_to_read: true });
    expect(aboutPage({ ...page, warnings: ["blurry", "illegible"] })).toBe(
      "Scanned, but no text could be made out",
    );
  });

  it("says what made it hard to read", () => {
    const hard = (...warnings: string[]) =>
      aboutPage(aPage({ source: "ocr", ocr_confidence: 0.7, hard_to_read: true, warnings }));
    expect(hard()).toBe("Scanned, hard to read");
    expect(hard("blurry")).toBe("Scanned, hard to read: it is blurry");
    expect(hard("blurry", "low_contrast", "low_resolution")).toBe(
      "Scanned, hard to read: it is blurry, faint and small",
    );
  });

  it("says nothing about a sheet, which has a name", () => {
    expect(aboutPage(aPage({ source: "sheet", label: "March" }))).toBeNull();
  });
});

describe("runs of pages in the same state", () => {
  it("puts neighbours together, so that a thousand pages are a few shapes", () => {
    const pages = [
      aPage({ number: 1 }),
      aPage({ number: 2 }),
      aPage({ number: 3, error_code: "x" }),
      aPage({ number: 5 }),
    ];
    expect(runsOf(pages, 6)).toEqual([
      { state: "read", first: 1, last: 2 },
      { state: "failed", first: 3, last: 3 },
      { state: "waiting", first: 4, last: 4 },
      { state: "read", first: 5, last: 5 },
      { state: "waiting", first: 6, last: 6 },
    ]);
  });

  it("knows a file without pages", () => {
    expect(runsOf([], 0)).toEqual([]);
  });
});
