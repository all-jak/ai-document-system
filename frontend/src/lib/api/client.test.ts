import { afterEach, describe, expect, it, vi } from "vitest";
import { api, call, isProblem } from "./client";

function answer(status: number, body: unknown, headers: Record<string, string> = {}) {
  const type = status >= 400 ? "application/problem+json" : "application/json";
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json(body, { status, headers: { "content-type": type, ...headers } }),
    ),
  );
}

async function failure(promise: Promise<unknown>) {
  try {
    await promise;
  } catch (error) {
    if (isProblem(error)) return error;
    throw error;
  }
  throw new Error("This was expected to fail.");
}

afterEach(() => vi.unstubAllGlobals());

describe("calling the API", () => {
  it("returns the answer itself", async () => {
    answer(200, { name: "Jakaria", email: null, role: "viewer" });
    await expect(call(api.GET("/v1/auth/me"))).resolves.toMatchObject({ name: "Jakaria" });
  });

  it("turns a problem into an error with its code, words and fields", async () => {
    answer(422, {
      title: "Not valid",
      status: 422,
      detail: "Use an amount such as 1234.50.",
      code: "invalid_value",
      errors: [{ field: "total", message: "Use an amount such as 1234.50." }],
      request_id: "r1",
    });
    const error = await failure(call(api.GET("/v1/stats")));
    expect(error).toMatchObject({ status: 422, code: "invalid_value", requestId: "r1" });
    expect(error.message).toBe("Use an amount such as 1234.50.");
    expect(error.fields).toEqual({ total: "Use an amount such as 1234.50." });
  });

  it("explains an answer that is no problem document, as a proxy in between sends", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("<h1>502</h1>", { status: 502 })),
    );
    const error = await failure(call(api.GET("/v1/stats")));
    expect(error).toMatchObject({ status: 502, code: "unavailable" });
    expect(error.message).toMatch(/server isn't answering/i);
  });

  it("tells a lost connection apart from a refusal", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );
    const error = await failure(call(api.GET("/v1/stats")));
    expect(error).toMatchObject({ status: 0, code: "offline" });
  });

  it("passes on that the caller gave up", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new DOMException("Aborted", "AbortError");
      }),
    );
    await expect(call(api.GET("/v1/stats"))).rejects.toMatchObject({ name: "AbortError" });
  });

  it("accepts an answer without content", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(null, { status: 204 })),
    );
    await expect(call(api.POST("/v1/auth/logout"))).resolves.toBeUndefined();
  });

  it("repeats a parameter for every value, as the API expects", async () => {
    answer(200, { items: [], next: null });
    await call(
      api.GET("/v1/documents", { params: { query: { status: ["queued", "processing"] } } }),
    );
    const request = vi.mocked(fetch).mock.calls[0]?.[0] as Request;
    expect(new URL(request.url).search).toBe("?status=queued&status=processing");
    expect(new URL(request.url).pathname).toBe("/api/v1/documents");
  });
});
