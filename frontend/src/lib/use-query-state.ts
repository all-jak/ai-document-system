"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

type Changes = Record<string, string | null>;

/**
 * Filters kept in the address, so that a view can be shared and the back button works. Only the
 * browser is told: the pages themselves don't depend on it, so the server isn't asked again.
 */
export function useQueryState() {
  return [useSearchParams(), setQueryState] as const;
}

const PAUSE_MS = 250;

/** The same for text, which the address hears of when the typing pauses for a moment. */
export function useTypedState(name: string): readonly [string, (text: string) => void] {
  const [params, setParams] = useQueryState();
  const inAddress = params.get(name) ?? "";
  const [typed, setTyped] = useState<string | null>(null);
  if (typed === inAddress) setTyped(null);

  useEffect(() => {
    if (typed === null) return;
    const timer = setTimeout(() => setParams({ [name]: typed }, "replace"), PAUSE_MS);
    return () => clearTimeout(timer);
  }, [name, typed, setParams]);

  return [typed ?? inAddress, setTyped];
}

/** Something without a value is left out of the address. */
export function setQueryState(changes: Changes, how: "push" | "replace" = "push"): void {
  const next = new URLSearchParams(location.search);
  for (const [name, value] of Object.entries(changes)) {
    if (value) next.set(name, value);
    else next.delete(name);
  }
  const query = next.toString();
  if (query === location.search.slice(1)) return;
  const address = query ? `?${query}` : location.pathname;
  if (how === "push") history.pushState(null, "", address);
  else history.replaceState(null, "", address);
}
