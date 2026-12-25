import { describe, expect, test } from "vitest";
import { MONEY, RATE, readDate, readNumber, UNCLEAR } from "./values";

describe("reading a number", () => {
  test.each([
    ["1234.50", "1234.50"],
    ["1,234.50", "1234.50"],
    ["1.234,50", "1234.50"],
    ["1 234,50 €", "1234.50"],
    ["£1,234.50", "1234.50"],
    ["CHF 1'234.50", "1234.50"],
    ["CHF 1’234.50", "1234.50"],
    ["₹12,34,567.00", "1234567.00"],
    ["1.234.567", "1234567"],
    ["1 234 567", "1234567"],
    ["12,5", "12.5"],
    ["0,42", "0.42"],
    ["19%", "19"],
    [".5", "0.5"],
    ["007", "7"],
  ])("%s is %s", (typed, expected) => {
    expect(readNumber(typed, UNCLEAR)).toEqual({ number: expected });
  });

  test.each([
    ["Rs. 500", "500"],
    ["Rs.500", "500"],
    ["Rs. 1,25,000.00", "125000.00"],
    ["S/. 50", "50"],
    ["Fr. 20.50", "20.50"],
    ["kr. 100", "100"],
    ["100 kr.", "100"],
    ["R$ 50,00", "50.00"],
    ["US$10", "10"],
    ["12,50 лв.", "12.50"],
  ])("the dot of a currency is no decimal point: %s is %s", (typed, expected) => {
    expect(readNumber(typed, UNCLEAR)).toEqual({ number: expected });
  });

  test.each([
    ["20.-", "20"],
    ["Fr. 20.–", "20"],
    ["20,--", "20"],
    ["1.200,-", "1200"],
    ["1'200.- CHF", "1200"],
    ["-1.200,-", "-1200"],
  ])("a dash in place of the decimals is no minus: %s is %s", (typed, expected) => {
    expect(readNumber(typed, UNCLEAR)).toEqual({ number: expected });
  });

  test.each(["-45.00", "(45.00)", "45.00-", "−45.00", "- £45.00", "(£45.00)"])(
    "%s is negative",
    (typed) => {
      expect(readNumber(typed, UNCLEAR)).toEqual({ number: "-45.00" });
    },
  );

  test.each([
    "",
    "abc",
    "12.34.5",
    "1,2,3",
    "12 34",
    "12 34 pieces of 5",
    "1.234 567",
    "--5",
    "1.2,3.4",
    "1.234.56",
  ])("%j is not a number", (typed) => {
    expect(readNumber(typed, UNCLEAR)).toBeNull();
  });

  test("a long number keeps every digit", () => {
    expect(readNumber("9,007,199,254,740,993.27", UNCLEAR)).toEqual({
      number: "9007199254740993.27",
    });
  });
});

describe("a single mark with three digits behind it", () => {
  test("can group thousands or separate decimals, so it is not guessed", () => {
    expect(readNumber("1,234", UNCLEAR)).toEqual({ either: ["1234", "1.234"] });
    expect(readNumber("-12.500", UNCLEAR)).toEqual({ either: ["-12500", "-12.500"] });
  });

  test("groups thousands in money, which has two decimals or none", () => {
    expect(readNumber("1,234", MONEY)).toEqual({ number: "1234" });
    expect(readNumber("12.500 €", MONEY)).toEqual({ number: "12500" });
  });

  test("separates decimals in a percentage", () => {
    expect(readNumber("8.875 %", RATE)).toEqual({ number: "8.875" });
    expect(readNumber("19,000", RATE)).toEqual({ number: "19.000" });
  });

  test("is clear where no thousands can be in front of it", () => {
    expect(readNumber("0.458", MONEY)).toEqual({ number: "0.458" });
    expect(readNumber("1234.567", MONEY)).toEqual({ number: "1234.567" });
    expect(readNumber("012.345", MONEY)).toEqual({ number: "12.345" });
    expect(readNumber(".125", MONEY)).toEqual({ number: "0.125" });
    expect(readNumber("1 234,567", MONEY)).toEqual({ number: "1234.567" });
  });
});

describe("reading a date", () => {
  test.each([
    ["2026-03-14", "2026-03-14"],
    ["14 March 2026", "2026-03-14"],
    ["14 Mar 2026", "2026-03-14"],
    ["March 14, 2026", "2026-03-14"],
    ["14-Mar-2026", "2026-03-14"],
    ["14.03.2026", "2026-03-14"],
    ["3.4.2026", "2026-04-03"],
    ["14/03/2026", "2026-03-14"],
    ["03/14/2026", "2026-03-14"],
    ["05/05/2026", "2026-05-05"],
    ["1. März 2026", "2026-03-01"],
    ["2026/03/14", "2026-03-14"],
    ["14.03.26", "2026-03-14"],
  ])("%s is %s", (typed, expected) => {
    expect(readDate(typed)).toEqual({ date: expected });
  });

  test("a date that can be read two ways is not guessed", () => {
    expect(readDate("03/04/2026")).toEqual({ either: ["2026-04-03", "2026-03-04"] });
  });

  test.each(["", "31.02.2026", "2026-13-01", "soon", "14/03", "99/99/2026"])(
    "%j is not a date",
    (typed) => {
      expect(readDate(typed)).toBeNull();
    },
  );
});
