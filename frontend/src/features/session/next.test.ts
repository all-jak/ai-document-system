import { describe, expect, it } from "vitest";
import { loginPath, safeNext } from "./next";

describe("coming back after signing in", () => {
  it("remembers the page that was asked for", () => {
    expect(loginPath("/review/7?after=3")).toBe("/login?next=%2Freview%2F7%3Fafter%3D3");
  });

  it("needs no note for the first page", () => {
    expect(loginPath("/")).toBe("/login");
  });

  it("returns to pages of this app only", () => {
    expect(safeNext("/search?q=paper")).toBe("/search?q=paper");
    for (const elsewhere of [
      "https://elsewhere.example",
      "//elsewhere.example",
      "/\\elsewhere.example",
      "/\t/elsewhere.example",
      "/.//elsewhere.example",
      "/x/..//elsewhere.example",
      "/%2e//elsewhere.example",
      "/./\\elsewhere.example",
      "javascript:alert(1)",
      "",
      null,
      undefined,
      ["/a", "/b"],
    ]) {
      expect(safeNext(elsewhere)).toBe("/");
    }
  });

  it("doesn't go round in circles", () => {
    expect(safeNext("/login?next=/login")).toBe("/");
  });
});
