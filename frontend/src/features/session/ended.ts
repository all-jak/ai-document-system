import { isProblem } from "@/lib/api/client";

/** Something that happens to the session, for the parts of the app that have to know. */
function news() {
  const listeners = new Set<() => void>();
  return {
    tell: () => {
      for (const listener of listeners) listener();
    },
    hear: (listener: () => void) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
}

/** The API didn't know who was asking. */
export const refused = news();
/** The same person is signed in again. */
export const renewed = news();

/** To be called with every error that an answer of the API has led to. */
export function noticeIfRefused(error: unknown): void {
  if (isProblem(error) && error.status === 401) refused.tell();
}
