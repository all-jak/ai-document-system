import { describe, expect, it } from "vitest";
import type { DocumentType } from "@/lib/api/types";
import { type Amounts, checksOf } from "./sums";

const plain: Amounts = {
  lines: ["60.00", "40.00"],
  subtotal: "100.00",
  discount: null,
  shipping: null,
  tax: "10.00",
  total: "110.00",
};

/** Each check in one line: "subtotal = lines + shipping: 108". */
function read(changes: Partial<Amounts>, kind: DocumentType = "invoice"): string[] {
  return checksOf({ ...plain, ...changes }, kind).map(
    ({ field, parts, sum, taxIncluded }) =>
      `${field} = ${parts.join(" + ")}${taxIncluded ? " with tax" : ""}: ${sum}`,
  );
}

describe("what the subtotal and the total are compared with", () => {
  it("compares the lines with the subtotal, and what is added to it with the total", () => {
    expect(read({})).toEqual(["subtotal = lines: 100", "total = subtotal + tax: 110"]);
  });

  it("leaves the lines out while one of them has no amount, or there are none", () => {
    expect(read({ lines: ["60.00", null] })).toEqual(["total = subtotal + tax: 110"]);
    expect(read({ lines: [] })).toEqual(["total = subtotal + tax: 110"]);
  });

  it("takes a discount off, whether it is printed with a minus or not", () => {
    const charged = { shipping: "8.00", total: "113.00" };
    const expected = "total = subtotal + discount + shipping + tax: 113";
    expect(read({ ...charged, discount: "5.00" })).toContain(expected);
    expect(read({ ...charged, discount: "-5.00" })).toContain(expected);
  });

  it("doesn't add again what the subtotal already has in it", () => {
    expect(read({ shipping: "8.00", subtotal: "108.00", total: "118.00" })).toEqual([
      "subtotal = lines + shipping: 108",
      "total = subtotal + tax: 118",
    ]);
    expect(read({ discount: "5.00", subtotal: "95.00", total: "105.00" })).toEqual([
      "subtotal = lines + discount: 95",
      "total = subtotal + tax: 105",
    ]);
  });

  it("shows what is charged twice as a subtotal that the lines don't come to", () => {
    expect(read({ shipping: "8.00", subtotal: "108.00", total: "126.00" })).toEqual([
      "subtotal = lines: 100",
      "total = subtotal + shipping + tax: 126",
    ]);
  });

  it("is not led astray by a cent of rounding", () => {
    const rounded = { lines: ["60.01", "40.00"], shipping: "8.00", total: "118.01" };
    expect(read(rounded)).toEqual([
      "subtotal = lines: 100.01",
      "total = subtotal + shipping + tax: 118",
    ]);
  });

  it("knows that the prices on a receipt may include the tax", () => {
    expect(read({ total: "100.00" }, "receipt")).toEqual([
      "subtotal = lines: 100",
      "total = subtotal with tax: 100",
    ]);
    expect(read({ total: "100.00" })).toContain("total = subtotal + tax: 110");
  });

  it("compares lines that include the tax with the total", () => {
    expect(read({ lines: ["66.00", "44.00"] })).toEqual([
      "total = lines with tax: 110",
      "total = subtotal + tax: 110",
    ]);
  });

  it("goes from the lines to the total where no subtotal is printed", () => {
    expect(read({ subtotal: null })).toEqual(["total = lines + tax: 110"]);
    expect(read({ subtotal: null, total: "100.00" })).toEqual(["total = lines with tax: 100"]);
    expect(read({ subtotal: null, tax: null, total: "100.00" })).toEqual(["total = lines: 100"]);
  });

  it("takes the amounts of a credit note as they are printed, if they fit", () => {
    const minus = { lines: ["-60.00", "-40.00"], subtotal: "-100.00", tax: "-10.00" };
    expect(read({ ...minus, total: "-110.00" }, "credit_note")).toEqual([
      "subtotal = lines: -100",
      "total = subtotal + tax: -110",
    ]);
  });

  it("takes them by their size if only some have a minus, as the title says it already", () => {
    const [, total] = checksOf({ ...plain, total: "-110.00" }, "credit_note");
    expect(total).toMatchObject({ parts: ["subtotal", "tax"], sum: "110", printed: "110" });
    const shipped = { subtotal: "-100.00", shipping: "-5.00", tax: "10.00", total: "115.00" };
    expect(read(shipped, "credit_note")).toEqual([
      "subtotal = lines: 100",
      "total = subtotal + shipping + tax: 115",
    ]);
    expect(read({ total: "-110.00" }, "invoice")).toContain("total = subtotal + tax: 110");
    const [, invoiced] = checksOf({ ...plain, total: "-110.00" }, "invoice");
    expect(invoiced?.printed).toBe("-110.00");
  });

  it("says nothing where there is only one amount to look at", () => {
    expect(read({ lines: [], tax: null, total: "100.00" })).toEqual([]);
    expect(read({ lines: [], subtotal: null })).toEqual([]);
  });
});
