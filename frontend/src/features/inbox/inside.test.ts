import { describe, expect, it } from "vitest";
import type { Document } from "@/lib/api/types";
import { aDocument } from "../../../tests/samples";
import { inside, unreadIn } from "./inside";

const first = {
  id: "r1",
  supplier_name: "Acme Ltd",
  invoice_number: "INV-7",
  total: "120.00",
  currency: "EUR",
} as NonNullable<Document["first_record"]>;

describe("what a file holds, in one line", () => {
  it("names the invoice when there is one, and leads to it", () => {
    expect(inside(aDocument({ records: 1, first_record: first }))).toEqual({
      text: "Acme Ltd, INV-7",
      href: "/review/r1",
    });
  });

  it("makes do with what is known", () => {
    const nameless = { ...first, supplier_name: null };
    expect(inside(aDocument({ first_record: nameless })).text).toBe("INV-7");
    const nothing = { ...first, supplier_name: null, invoice_number: null };
    expect(inside(aDocument({ first_record: nothing })).text).toBe("One invoice, not named");
  });

  it("counts several, and says how many wait", () => {
    const batch = aDocument({ id: "d1", records: 12, waiting: 3, first_record: first });
    expect(inside(batch)).toEqual({
      text: "12 invoices, 3 to review",
      href: "/documents/d1",
    });
    expect(inside({ ...batch, waiting: 0 }).text).toBe("12 invoices");
  });

  it("gives the reason for a failure", () => {
    const failed = aDocument({ status: "failed", records: 0, error_message: "It is damaged." });
    expect(inside(failed)).toEqual({ text: "It is damaged.", href: null });
  });

  it("says that nothing was found only once the reading is over", () => {
    expect(inside(aDocument({ records: 0, status: "needs_review" })).text).toBe("No invoice found");
    expect(inside(aDocument({ records: 0, status: "processing" })).text).toBe("");
  });
});

describe("pages that couldn't be read", () => {
  it("are counted, with the way to them", () => {
    expect(unreadIn(aDocument({ id: "d1", pages_failed: 8 }))).toEqual({
      text: "8 pages couldn’t be read",
      href: "/documents/d1?view=pages",
    });
    expect(unreadIn(aDocument({ pages_failed: 1 }))?.text).toBe("1 page couldn’t be read");
  });

  it("aren't mentioned when there are none, or when the whole file has failed", () => {
    expect(unreadIn(aDocument())).toBeNull();
    expect(unreadIn(aDocument({ status: "failed", pages_failed: 3 }))).toBeNull();
  });
});
