import { describe, expect, it } from "vitest";
import { exportAddress } from "@/lib/api/queries";
import { filtersIn } from "./filters";

const read = (query: string) => filtersIn(new URLSearchParams(query));

describe("the filters in an address", () => {
  it("become what the API asks for", () => {
    const { filters, troubles } = read(
      "supplier=+Quinn+&from=2026-01-01&to=2026-03-31&least=1.000,50&most=5000" +
        "&currency=USD&state=needs_review&type=credit_note",
    );
    expect(filters).toEqual({
      supplier: "Quinn",
      date_from: "2026-01-01",
      date_to: "2026-03-31",
      total_min: "1000.50",
      total_max: "5000",
      currency: "USD",
      status: "needs_review",
      document_type: "credit_note",
    });
    expect(troubles).toEqual({});
  });

  it("count as none when the boxes are empty", () => {
    expect(read("q=toner&supplier=++")).toEqual({ filters: {}, troubles: {} });
  });

  it("are left out when the app itself would never have written them", () => {
    expect(read("state=lost&type=poem&currency=dollars&from=yesterday").filters).toEqual({});
  });

  it("say which amount can't be read", () => {
    const { filters, troubles } = read("least=a+lot&most=500");
    expect(filters).toEqual({ total_max: "500" });
    expect(troubles).toEqual({ least: "“a lot” is not an amount, so this box is ignored." });
  });

  it("say when a range ends before it starts", () => {
    const { troubles } = read("from=2026-03-01&to=2026-02-01&least=500&most=20.5");
    expect(troubles).toEqual({
      to: "The last date is before the first one, so nothing can match.",
      most: "The largest total is below the smallest one, so nothing can match.",
    });
  });
});

it("downloads the invoices that pass the filters", () => {
  expect(exportAddress({ supplier: "Quinn & Sons", total_min: "100" })).toBe(
    "/api/v1/records/export.csv?supplier=Quinn+%26+Sons&total_min=100",
  );
  expect(exportAddress({})).toBe("/api/v1/records/export.csv");
});
