import { describe, expect, it } from "vitest";
import { add, isDecimal, multiply, sameValue, subtract } from "./decimal";

describe("exact sums of amounts kept as text", () => {
  it("adds without the errors of floating point", () => {
    expect(add("0.1", "0.2")).toBe("0.3");
    expect(add("1000000000000000.01", "0.02")).toBe("1000000000000000.03");
    expect(add()).toBe("0");
  });

  it("subtracts below zero", () => {
    expect(subtract("10", "12.5")).toBe("-2.5");
    expect(subtract("-1.25", "-1.25")).toBe("0");
  });

  it("multiplies", () => {
    expect(multiply("3", "19.99")).toBe("59.97");
    expect(multiply("-0.5", "0.5")).toBe("-0.25");
  });

  it("knows that trailing zeros mean nothing", () => {
    expect(sameValue("12.50", "12.5")).toBe(true);
    expect(sameValue("12.50", "12.51")).toBe(false);
    expect(sameValue(null, "0")).toBe(false);
    expect(sameValue(null, null)).toBe(true);
  });

  it("only accepts plain numbers", () => {
    expect(isDecimal("-12.50")).toBe(true);
    expect(isDecimal("1,200")).toBe(false);
    expect(isDecimal("")).toBe(false);
    expect(isDecimal("1e5")).toBe(false);
  });
});
