import { useMemo, useSyncExternalStore } from "react";
import { beforeEach, vi } from "vitest";

/**
 * Stands in for "next/navigation". Like the real one it notices when the address is changed with
 * the browser's own history.
 */
export const router = { push: vi.fn(), replace: vi.fn(), refresh: vi.fn() };
export const useRouter = () => router;

beforeEach(() => {
  router.push.mockClear();
  router.replace.mockClear();
  router.refresh.mockClear();
});

const listeners = new Set<() => void>();
for (const how of ["pushState", "replaceState"] as const) {
  const change = history[how].bind(history);
  history[how] = (...to) => {
    change(...to);
    for (const listener of listeners) listener();
  };
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export const usePathname = () => useSyncExternalStore(subscribe, () => location.pathname);

export function useSearchParams() {
  const search = useSyncExternalStore(subscribe, () => location.search);
  return useMemo(() => new URLSearchParams(search), [search]);
}
