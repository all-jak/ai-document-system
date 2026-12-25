import "server-only";
import { cookies } from "next/headers";
import { cache } from "react";
import { API_URL } from "@/lib/api/address";
import type { Me } from "@/lib/api/types";
import { SESSION_COOKIES } from "./cookie";

/** Who is signed in, asked once per request. */
export const currentUser = cache(async (): Promise<Me | null> => {
  const jar = await cookies();
  const session = SESSION_COOKIES.map((name) => jar.get(name)).find(Boolean);
  if (!session) return null;
  const response = await fetch(`${API_URL}/v1/auth/me`, {
    headers: { cookie: `${session.name}=${session.value}` },
    cache: "no-store",
    signal: AbortSignal.timeout(10_000),
  });
  if (response.status === 401) return null;
  if (!response.ok) throw new Error(`The API answered with ${response.status}.`);
  return response.json();
});
