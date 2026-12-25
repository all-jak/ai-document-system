import { describe, expect, it } from "vitest";
import { ago, amount, count, day, duration, fileSize, place, quantity, rate } from "./format";

describe("amount", () => {
  it.each([
    ["1234.5", "EUR", "1,234.50"],
    ["1234", null, "1,234.00"],
    ["1234", "JPY", "1,234"],
    ["1.5", "KWD", "1.500"],
    ["-12", "EUR", "−12.00"],
    ["0", "EUR", "0.00"],
  ])("writes %s %s as %s", (value, currency, shown) => {
    expect(amount(value, currency)).toBe(shown);
  });

  it("never drops a digit that was read", () => {
    expect(amount("0.12345", "EUR")).toBe("0.12345");
    expect(amount("1234.5", "JPY")).toBe("1,234.5");
    expect(amount("12345678901234567.89", "EUR")).toBe("12,345,678,901,234,567.89");
  });

  it("leaves out the zeros that a database adds", () => {
    expect(amount("1234.5000", "EUR")).toBe("1,234.50");
    expect(amount("1234.0000", "JPY")).toBe("1,234");
  });

  it("never looks like a thousand when it has three decimals", () => {
    expect(amount("1.799", "EUR")).toBe("1.7990");
    expect(amount("-12.345", null)).toBe("−12.3450");
    expect(amount("1.234", "JPY")).toBe("1.2340");
    expect(amount("1.234", "KWD")).toBe("1.234");
    expect(amount("0.125", "EUR")).toBe("0.125");
    expect(amount("1234.567", "EUR")).toBe("1,234.567");
  });

  it("copes with a currency nobody knows", () => {
    expect(amount("5", "???")).toBe("5.00");
  });
});

describe("quantities and rates", () => {
  it.each([
    ["10.0000", "10"],
    ["1234", "1234"],
    ["2.50", "2.5"],
    ["0.458", "0.458"],
    ["1.234", "1.2340"],
    ["1234.567", "1234.567"],
    ["-3", "−3"],
  ])("writes a quantity of %s as %s", (value, shown) => {
    expect(quantity(value)).toBe(shown);
  });

  it("writes a rate as it is, because none is a thousand", () => {
    expect(rate("19.0000")).toBe("19");
    expect(rate("8.875")).toBe("8.875");
  });
});

describe("day", () => {
  it("spells the month out, so that it can't be read two ways", () => {
    expect(day("2026-04-03")).toBe("3 Apr 2026");
  });
});

describe("ago", () => {
  const now = new Date("2026-05-20T15:00:00Z");
  it.each([
    ["2026-05-20T14:59:40Z", "just now"],
    ["2026-05-20T15:00:05Z", "just now"],
    ["2026-05-20T14:55:00Z", "5 min ago"],
    ["2026-05-20T12:10:00Z", "2 h ago"],
    ["2026-05-19T12:10:00Z", "yesterday"],
    ["2026-05-16T12:10:00Z", "4 days ago"],
    ["2026-04-03T12:00:00Z", "3 Apr"],
    ["2025-04-03T12:00:00Z", "3 Apr 2025"],
  ])("shows %s as %s", (time, shown) => {
    expect(ago(time, now)).toBe(shown);
  });
});

describe("counts, sizes and ranges", () => {
  it("counts in words", () => {
    expect(count(1, "page")).toBe("1 page");
    expect(count(1200, "page")).toBe("1,200 pages");
    expect(count(0, "entry", "entries")).toBe("0 entries");
  });

  it.each([
    [0, "0 KB"],
    [400, "1 KB"],
    [52_300, "52 KB"],
    [1_440_000, "1.4 MB"],
    [250_000_000, "250 MB"],
    [1_250_000_000, "1.3 GB"],
  ])("writes %i bytes as %s", (bytes, shown) => {
    expect(fileSize(bytes)).toBe(shown);
  });

  it("names a place in a file as people know it, never splitting its number off", () => {
    expect(place({ page: 3 })).toBe("page\u00a03");
    expect(place({ page: 3, last: 5 })).toBe("pages\u00a03–5");
    expect(place({ page: 7, sheet: null, row: 1409 })).toBe("row\u00a01409");
    expect(place({ page: 7, sheet: "May", row: 12 })).toBe("sheet May, row\u00a012");
    expect(place({ page: 7, sheet: "Invoice", row: null })).toBe("sheet Invoice");
  });

  it.each([
    [0.4, "0.4 s"],
    [4.21, "4.2 s"],
    [42.3, "42 s"],
    [75, "1 min 15 s"],
    [120, "2 min"],
    [7265, "2 h 1 min"],
  ])("writes %d seconds as %s", (seconds, shown) => {
    expect(duration(seconds)).toBe(shown);
  });
});
