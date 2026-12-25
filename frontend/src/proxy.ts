import { type NextRequest, NextResponse } from "next/server";
import { SESSION_COOKIES } from "@/features/session/cookie";
import { loginPath } from "@/features/session/next";
import { contentSecurityPolicy } from "@/lib/csp";

/**
 * Runs before every page. Gives it a fresh nonce for its scripts, and sends people without a
 * session to sign in. Whether a session is still good is decided by the API, not here.
 */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const signedIn = SESSION_COOKIES.some((name) => request.cookies.has(name));
  if (!signedIn && pathname !== "/login") {
    return NextResponse.redirect(new URL(loginPath(pathname + search), request.url));
  }

  const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
  const protocol = request.headers.get("x-forwarded-proto") ?? request.nextUrl.protocol;
  const policy = contentSecurityPolicy(nonce, {
    development: process.env.NODE_ENV === "development",
    secure: protocol.startsWith("https"),
  });
  const headers = new Headers(request.headers);
  headers.set("x-nonce", nonce);
  headers.set("x-path", pathname + search);
  // Next.js reads the nonce for its own scripts from here.
  headers.set("content-security-policy", policy);

  const response = NextResponse.next({ request: { headers } });
  response.headers.set("content-security-policy", policy);
  return response;
}

export const config = {
  // Not the API: a request that passes through here is held in memory, and uploads are large.
  matcher: ["/((?!api/|_next/static|_next/image|favicon.ico|icon.svg).*)"],
};
