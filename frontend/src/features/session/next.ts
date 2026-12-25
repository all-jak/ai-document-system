/** The way to the sign-in page and back again. */

export function loginPath(wanted: string): string {
  return wanted === "/" ? "/login" : `/login?next=${encodeURIComponent(wanted)}`;
}

/** Only a path of this app is followed, so a prepared link can't lead somewhere else. */
export function safeNext(wanted: unknown): string {
  if (typeof wanted !== "string" || !wanted.startsWith("/")) return "/";
  const here = "http://app.invalid";
  const url = URL.parse(wanted, here);
  if (!url || url.origin !== here || url.pathname === "/login") return "/";
  const path = url.pathname + url.search;
  // "/.//elsewhere.example" was a path of this app, but what it comes to is another address.
  return path.startsWith("//") ? "/" : path;
}
