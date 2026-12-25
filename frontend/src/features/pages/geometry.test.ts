import { describe, expect, it } from "vitest";
import type { Box, Word } from "@/lib/api/types";
import { roomAround, scrolledTo } from "./geometry";

describe("the room around a value", () => {
  const size = { width: 1000, height: 1000 };
  const total: Box = [0.7, 0.5, 0.8, 0.52];
  const itself: Word = ["1,200.00", 0.7, 0.5, 0.8, 0.52];
  const room = (...words: Word[]) => roomAround(total, [itself, ...words], size, 2, 4);

  it("is all that is wanted when nothing is near", () => {
    expect(room(["Thanks", 0.1, 0.9, 0.2, 0.92])).toEqual([4, 4, 4, 4]);
  });

  it("ends before the words above, below and beside it", () => {
    expect(room(["200.00", 0.72, 0.475, 0.8, 0.495])).toEqual([4, 3, 4, 4]);
    expect(room(["Paid", 0.7, 0.523, 0.75, 0.54])).toEqual([4, 4, 4, 1]);
    expect(room(["EUR", 0.66, 0.5, 0.697, 0.52], ["*", 0.8035, 0.5, 0.81, 0.52])).toEqual([
      1, 4, 1.5, 4,
    ]);
  });

  it("is nothing at all where lines touch each other", () => {
    expect(room(["200.00", 0.72, 0.48, 0.8, 0.501])).toEqual([4, 0, 4, 4]);
  });

  it("isn't taken by words in another column or by its own", () => {
    expect(room(["Tax", 0.1, 0.48, 0.2, 0.499], ["1,200", 0.7, 0.5, 0.75, 0.52])).toEqual([
      4, 4, 4, 4,
    ]);
  });
});

describe("bringing something into view", () => {
  const view = { at: 100, size: 300 };

  it("leaves everything where it is when it can be seen", () => {
    expect(scrolledTo(150, 250, view, 20)).toBeNull();
  });

  it("puts it in the middle otherwise", () => {
    expect(scrolledTo(390, 410, view, 20)).toBe(250);
    expect(scrolledTo(90, 130, view, 20)).toBe(-40);
  });

  it("shows the end that matters of something that doesn't fit", () => {
    expect(scrolledTo(50, 650, view, 10, "start")).toBe(40);
    expect(scrolledTo(50, 650, view, 10, "end")).toBe(360);
    expect(scrolledTo(50, 650, view, 10)).toBe(200);
  });

  it("stays at that end once it is there", () => {
    expect(scrolledTo(50, 650, { at: 360, size: 300 }, 10, "end")).toBeNull();
    expect(scrolledTo(50, 650, { at: 40, size: 300 }, 10, "start")).toBeNull();
  });
});
