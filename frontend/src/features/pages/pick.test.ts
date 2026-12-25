import { describe, expect, it } from "vitest";
import type { Word } from "@/lib/api/types";
import { around, textIn, wordAt } from "./pick";

// Two lines: "Total due 1 234,50" and "EUR" below it.
const words: Word[] = [
  ["1", 0.6, 0.1, 0.62, 0.12],
  ["Total", 0.1, 0.1, 0.18, 0.12],
  ["due", 0.2, 0.101, 0.25, 0.121],
  ["234,50", 0.63, 0.1, 0.72, 0.12],
  ["EUR", 0.6, 0.14, 0.66, 0.16],
];

describe("picking words off a page", () => {
  it("finds the word under the pointer", () => {
    expect(wordAt(words, 0.14, 0.11)).toBe(1);
    expect(wordAt(words, 0.4, 0.5)).toBeNull();
  });

  it("forgives a click just beside a word", () => {
    expect(wordAt(words, 0.183, 0.11)).toBe(1);
  });

  it("reads the words in a rectangle line by line, from left to right", () => {
    expect(textIn(words, [0.59, 0.09, 0.73, 0.17])).toBe("1 234,50 EUR");
    expect(textIn(words, [0.05, 0.09, 0.73, 0.13])).toBe("Total due 1 234,50");
  });

  it("only takes words that are mostly inside", () => {
    expect(textIn(words, [0.17, 0.09, 0.3, 0.13])).toBe("due");
  });

  it("draws one box around several", () => {
    expect(around([words[0] as Word, words[3] as Word])).toEqual([0.6, 0.1, 0.72, 0.12]);
  });
});
