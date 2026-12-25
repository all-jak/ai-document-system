import { afterEach, beforeEach, vi } from "vitest";

/** What the app asked the API, in the order it asked. */
export type Asked = {
  method: string;
  path: string;
  body: unknown;
  headers: Headers;
  query: string;
};
type Answer = (asked: Asked) => unknown;

/**
 * Stands in for the API: answers by method and path, such as "GET /v1/records/1". An answer that
 * is a Response is sent as it is, anything else as JSON. Whatever a test did not foresee fails.
 */
export function fakeApi(): { asked: Asked[]; answer: (routes: Record<string, Answer>) => void } {
  const asked: Asked[] = [];
  let routes: Record<string, Answer> = {};

  beforeEach(() => {
    asked.length = 0;
    routes = {};
    vi.stubGlobal("fetch", async (request: Request) => {
      const { pathname, search } = new URL(request.url);
      const text = await request.text();
      const one: Asked = {
        method: request.method,
        path: pathname.replace(/^\/api/, ""),
        body: text ? JSON.parse(text) : null,
        headers: request.headers,
        query: search,
      };
      asked.push(one);
      const route = routes[`${one.method} ${one.path}`];
      if (!route) return problem(404, "not_found", `Nothing answers ${one.method} ${one.path}.`);
      const answer = await route(one);
      return answer instanceof Response ? answer : Response.json(answer);
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  return { asked, answer: (more) => Object.assign(routes, more) };
}

export function problem(
  status: number,
  code: string,
  detail: string,
  errors: { field: string; message: string }[] = [],
): Response {
  return Response.json({ detail, code, errors, status, request_id: "r1" }, { status });
}
