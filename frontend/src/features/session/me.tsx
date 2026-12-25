"use client";

import { createContext, type ReactNode, useContext, useEffect, useState } from "react";
import type { Me } from "@/lib/api/types";

const Signed = createContext<{ me: Me; leave: () => void } | null>(null);

export function MeProvider({ me, children }: { me: Me; children: ReactNode }) {
  const [gone, setGone] = useState(false);

  useEffect(() => {
    if (!gone) return;
    // Browsers may keep this page as it was, for the way back.
    const reload = (event: PageTransitionEvent) => event.persisted && location.reload();
    window.addEventListener("pageshow", reload);
    location.assign("/login");
    return () => window.removeEventListener("pageshow", reload);
  }, [gone]);

  return (
    <Signed.Provider value={{ me, leave: () => setGone(true) }}>
      {gone ? null : children}
    </Signed.Provider>
  );
}

function useSigned() {
  const signed = useContext(Signed);
  if (!signed) throw new Error("This needs somebody to be signed in.");
  return signed;
}

export function useMe(): Me {
  return useSigned().me;
}

/** Takes everything off the screen at once and opens the sign-in page. */
export function useLeave(): () => void {
  return useSigned().leave;
}

/** What this person may do. The API decides again on every request. */
export function useRights(): { review: boolean; remove: boolean } {
  const { role } = useMe();
  return { review: role !== "viewer", remove: role === "admin" };
}
