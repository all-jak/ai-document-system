import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

type ProblemBody = components["schemas"]["Problem"];

/** Something the API refused or could not do, in words a person can act on. */
export class Problem extends Error {
  override name = "Problem";
  readonly status: number;
  readonly code: string;
  readonly fields: Record<string, string>;
  readonly requestId: string | null;

  constructor(
    message: string,
    details: { status: number; code: string; fields?: Record<string, string>; requestId?: string },
  ) {
    super(message);
    this.status = details.status;
    this.code = details.code;
    this.fields = details.fields ?? {};
    this.requestId = details.requestId ?? null;
  }
}

export function isProblem(error: unknown): error is Problem {
  return error instanceof Problem;
}

const origin = typeof location === "undefined" ? "http://localhost" : location.origin;

export const api = createClient<paths>({
  baseUrl: `${origin}/api`,
  fetch: (request) => fetch(request),
});

type Answer<T> = { data?: T; error?: unknown; response: Response };

/** Waits for an answer and returns its content, or throws a Problem. */
export async function call<T>(answer: Promise<Answer<T>>): Promise<T> {
  let settled: Answer<T>;
  try {
    settled = await answer;
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw offline();
  }
  if (!settled.response.ok) throw problemFrom(settled.response.status, settled.error);
  return settled.data as T;
}

export function offline(): Problem {
  return new Problem("There is no connection to the server. Check your network and try again.", {
    status: 0,
    code: "offline",
  });
}

export function problemFrom(status: number, body: unknown): Problem {
  if (isProblemBody(body)) {
    return new Problem(body.detail, {
      status,
      code: body.code,
      requestId: body.request_id,
      fields: Object.fromEntries((body.errors ?? []).map(({ field, message }) => [field, message])),
    });
  }
  // Not the API's own words, so something in front of it answered.
  return new Problem("The server isn't answering properly. Try again in a minute.", {
    status,
    code: "unavailable",
  });
}

function isProblemBody(body: unknown): body is ProblemBody {
  return typeof body === "object" && body !== null && "detail" in body && "code" in body;
}
