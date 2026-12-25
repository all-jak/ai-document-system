import { describe, expect, it } from "vitest";
import { contentSecurityPolicy } from "./csp";

function rules(policy: string) {
  return new Map(
    policy.split("; ").map((rule) => {
      const [name = "", ...sources] = rule.split(" ");
      return [name, sources] as const;
    }),
  );
}

describe("content security policy", () => {
  const live = rules(contentSecurityPolicy("abc", { development: false, secure: true }));

  it("runs only scripts that carry this page's nonce", () => {
    expect(live.get("script-src")).toEqual(["'self'", "'nonce-abc'", "'strict-dynamic'"]);
  });

  it("lets nobody frame the app, swap its base or send its forms elsewhere", () => {
    expect(live.get("frame-ancestors")).toEqual(["'none'"]);
    expect(live.get("base-uri")).toEqual(["'none'"]);
    expect(live.get("form-action")).toEqual(["'self'"]);
    expect(live.get("object-src")).toEqual(["'none'"]);
  });

  it("allows no style sheet without the nonce", () => {
    expect(live.get("style-src")).toEqual(["'self'", "'nonce-abc'"]);
  });

  it("asks for encrypted requests only where the page itself came encrypted", () => {
    expect(live.has("upgrade-insecure-requests")).toBe(true);
    const local = rules(contentSecurityPolicy("abc", { development: false, secure: false }));
    expect(local.has("upgrade-insecure-requests")).toBe(false);
  });

  it("allows what the development server needs, and only there", () => {
    const local = rules(contentSecurityPolicy("abc", { development: true, secure: false }));
    expect(local.get("script-src")).toContain("'unsafe-eval'");
    expect(live.get("script-src")).not.toContain("'unsafe-eval'");
  });
});
