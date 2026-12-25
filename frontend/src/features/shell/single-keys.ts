import { useEffect, useRef, useSyncExternalStore } from "react";

/**
 * Shortcuts with a single key. Speech input and an unsteady hand press such keys without meaning
 * to, so they can be turned off.
 */

const STORED = "ai-doc-system.single-keys";

let on = true;
const listeners = new Set<() => void>();

function load(): void {
  try {
    on = localStorage.getItem(STORED) !== "off";
  } catch {
    // This browser keeps nothing. The choice lasts until the page is closed.
  }
  for (const listener of listeners) listener();
}

if (typeof window !== "undefined") {
  load();
  // The choice was made in another tab.
  window.addEventListener("storage", load);
}

export function turnSingleKeys(next: boolean): void {
  on = next;
  try {
    if (next) localStorage.removeItem(STORED);
    else localStorage.setItem(STORED, "off");
  } catch {
    // As above.
  }
  for (const listener of listeners) listener();
}

export function useAreSingleKeysOn(): boolean {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => on,
    () => true,
  );
}

/** Whether keys pressed now are text for some box. */
function isTyping(target: EventTarget | null): boolean {
  return (
    target instanceof HTMLElement &&
    (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName))
  );
}

export function useSingleKeys(actions: Readonly<Record<string, () => void>>): void {
  const latest = useRef(actions);
  useEffect(() => {
    latest.current = actions;
  });
  useEffect(() => {
    function press(event: KeyboardEvent) {
      if (!on || event.ctrlKey || event.metaKey || event.altKey || isTyping(event.target)) return;
      const act = latest.current[event.key.toLowerCase()];
      if (!act) return;
      event.preventDefault();
      act();
    }
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  }, []);
}
