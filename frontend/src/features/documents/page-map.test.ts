import { describe, expect, it } from "vitest";
import { drawMarks, pageAt, placeOf } from "./page-map";

describe("the map of the pages", () => {
  it("fills one row after the other", () => {
    expect(placeOf(1, 10)).toEqual({ x: 0, y: 0 });
    expect(placeOf(10, 10)).toEqual({ x: 117, y: 0 });
    expect(placeOf(11, 10)).toEqual({ x: 0, y: 16 });
  });

  it("knows which page is at a point", () => {
    for (const page of [1, 9, 10, 11, 23]) {
      const { x, y } = placeOf(page, 10);
      expect(pageAt(x + 4, y + 6, 10, 23)).toBe(page);
    }
  });

  it("knows no page beside the marks", () => {
    expect(pageAt(-1, 5, 10, 23)).toBeNull();
    expect(pageAt(131, 5, 10, 23)).toBeNull();
    const { x, y } = placeOf(24, 10);
    expect(pageAt(x + 4, y + 6, 10, 23)).toBeNull();
  });

  it("draws all pages in the same state as one shape", () => {
    const shapes = drawMarks(
      [
        { state: "read", first: 1, last: 2 },
        { state: "failed", first: 3, last: 3 },
        { state: "read", first: 4, last: 4 },
      ],
      2,
    );
    expect(shapes.read.match(/M/g)).toHaveLength(3);
    expect(shapes.failed).toBe("M0 16h9v12h-9z");
    expect(shapes.waiting).toBe("");
  });
});
