import { describe, expect, it } from "vitest";
import { sameValue } from "@/lib/decimal";
import { aField, anInvoice } from "../../../tests/samples";
import type { Box } from "./fields";
import { decimalMarkOf, read, shown } from "./reading";

const euro = { currency: "EUR" };
const dinar = { currency: "KWD" };

describe("what a box shows", () => {
  it("writes values the way people read them", () => {
    expect(shown("total", "1250.00", "EUR")).toBe("1,250.00");
    expect(shown("invoice_date", "2026-04-03", null)).toBe("3 Apr 2026");
    expect(shown("supplier_name", "Acme Ltd", null)).toBe("Acme Ltd");
    expect(shown("total", null, "EUR")).toBe("");
  });

  it("writes the numbers of a line without padding", () => {
    expect(shown("quantity", "10.0000", "EUR")).toBe("10");
    expect(shown("unit_price", "2.5", "EUR")).toBe("2.50");
    expect(shown("tax_rate", "19.0000", "EUR")).toBe("19");
  });

  it("can be read again without getting another value", () => {
    const boxes: Box[] = ["total", "amount", "unit_price", "quantity", "tax_rate"];
    const values = ["0", "0.5", "0.458", "1.234", "-12.5", "12.500", "99.99", "999.999"];
    const large = ["1234", "-1234.5", "1234.567", "12500", "1234567.891", "0.0125", "12.3456"];
    for (const currency of ["EUR", "JPY", "KWD", "TND", null]) {
      for (const box of boxes) {
        for (const value of [...values, ...large]) {
          const again = read(box, shown(box, value, currency), { currency });
          const said = `${box} of ${value} in ${currency} is ${JSON.stringify(again)}`;
          expect("value" in again && sameValue(again.value, value), said).toBe(true);
        }
      }
    }
  });
});

describe("reading what was typed", () => {
  it("takes amounts and dates in any usual form", () => {
    expect(read("total", "1.234,50 €", euro)).toEqual({ value: "1234.50" });
    expect(read("invoice_date", "3 April 2026", euro)).toEqual({ value: "2026-04-03" });
    expect(read("supplier_name", "  Acme   Ltd ", euro)).toEqual({ value: "Acme Ltd" });
    expect(read("currency", "eur", euro)).toEqual({ value: "EUR" });
  });

  it("treats an empty box as a value that isn't there", () => {
    expect(read("total", "  ", euro)).toEqual({ value: null });
  });

  it("says what to type instead of guessing", () => {
    expect(read("total", "forty", euro)).toEqual({ problem: "Type an amount such as 1,234.50." });
    expect(read("invoice_date", "soon", euro)).toEqual({
      problem: "Type a date such as 3 Apr 2026.",
    });
    expect(read("quantity", "ten", euro)).toEqual({ problem: "Type a number." });
    expect(read("tax_rate", "full", euro)).toEqual({ problem: "Type a percentage such as 19." });
  });

  it("doesn't take a percentage for an amount", () => {
    expect(read("discount", "10%", euro)).toEqual({ problem: "Type an amount such as 1,234.50." });
    expect(read("discount_rate", "10%", euro)).toEqual({ value: "10" });
  });

  it("asks when a date can be read two ways", () => {
    expect(read("invoice_date", "03/04/2026", euro)).toEqual({
      problem: "Which day is meant?",
      either: ["2026-04-03", "2026-03-04"],
    });
  });
});

describe("a number with three digits behind its only mark", () => {
  it("is a thousand in euros and yen, and has decimals in Kuwaiti dinars", () => {
    expect(read("total", "12.500", euro)).toEqual({ value: "12500" });
    expect(read("total", "12.500", { currency: "JPY" })).toEqual({ value: "12500" });
    expect(read("total", "12.500", dinar)).toEqual({ value: "12.500" });
  });

  it("is asked about where both happen", () => {
    const either = { problem: "Which number is meant?", either: ["1234", "1.234"] };
    expect(read("quantity", "1.234", euro)).toEqual(either);
    expect(read("quantity", "1,234", dinar)).toEqual(either);
    expect(read("unit_price", "1,234", euro)).toEqual(either);
    expect(read("total", "1,234", dinar)).toEqual(either);
    expect(read("unit_price", "1,234", { currency: "JPY" })).toEqual({ value: "1234" });
  });

  it("is a rate of so many percent, whatever the mark", () => {
    expect(read("tax_rate", "8,875", euro)).toEqual({ value: "8.875" });
  });

  it("means what it means elsewhere on the page when it was clicked there", () => {
    expect(read("quantity", "1.234", { ...euro, decimal: "," })).toEqual({ value: "1234" });
    expect(read("quantity", "1.234", { ...euro, decimal: "." })).toEqual({ value: "1.234" });
    expect(read("total", "1.234", { currency: "TND", decimal: "," })).toEqual({ value: "1234" });
    expect(read("total", "1.234", { ...euro, decimal: "." })).toEqual({ value: "1234" });
  });
});

describe("the decimal mark of an invoice", () => {
  const quoted = (value: string, quote: string) =>
    aField(value, { evidence: { page: 1, quote, box: null } });

  const markIn = (...amounts: [value: string, quote: string][]) => {
    const [subtotal, tax, total] = amounts.map(([value, quote]) => quoted(value, quote));
    return decimalMarkOf(
      anInvoice({
        fields: { ...(subtotal && { subtotal }), ...(tax && { tax }), ...(total && { total }) },
      }),
    );
  };

  it("shows in the amounts that were read from its pages", () => {
    expect(markIn(["1234.50", "1.234,50 €"])).toBe(",");
    expect(markIn(["200.00", "£200.00"])).toBe(".");
    expect(markIn(["-45.10", "(45.10)"])).toBe(".");
    expect(markIn(["1234.50", "CHF 1'234.50"])).toBe(".");
    expect(markIn(["12.50", "KD 12.500"])).toBe(".");
  });

  it("shows in the other mark, where that groups thousands", () => {
    expect(markIn(["1000.00", "1,000"])).toBe(".");
    expect(markIn(["1000.00", "1.000"])).toBe(",");
  });

  it("isn't known where the amounts say nothing, or don't agree", () => {
    expect(markIn(["200.00", "200"])).toBeNull();
    expect(markIn(["200.00", "about two hundred"])).toBeNull();
    expect(markIn(["10.50", "10,50"], ["2.00", "2.00"])).toBeNull();
  });
});
