"use client";

import { QueryClientProvider } from "@tanstack/react-query";
import { usePathname } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";
import { HintProvider } from "@/components/hint";
import { Toasts } from "@/components/toast";
import { LiveUpdates } from "@/features/live/live";
import { writtenBy } from "@/features/review/use-draft";
import { MeProvider, useMe } from "@/features/session/me";
import { SignInAgain } from "@/features/session/sign-in-again";
import { DropArea } from "@/features/upload/drop-area";
import { UploadProvider } from "@/features/upload/uploads";
import type { Me } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { queryClient } from "@/lib/query-client";
import { AccountOnPhone } from "./account";
import { Rail } from "./rail";
import { Shortcuts } from "./shortcuts";

/** Everything around the pages, for somebody who is signed in. */
export function App({ me, children }: { me: Me; children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient()}>
      <MeProvider me={me}>
        <HintProvider>
          <Toasts>
            <LiveUpdates>
              <UploadProvider>
                <DropArea>
                  <Shell>{children}</Shell>
                </DropArea>
                <SignInAgain />
              </UploadProvider>
            </LiveUpdates>
          </Toasts>
        </HintProvider>
      </MeProvider>
    </QueryClientProvider>
  );
}

/** Pages on which a document stands beside something else. */
const NEEDS_ROOM = /^\/(review\/.|cross-check\/[^/]+\/pair)/;

function Shell({ children }: { children: ReactNode }) {
  const compact = NEEDS_ROOM.test(usePathname());
  const { email } = useMe();
  useEffect(() => writtenBy(email), [email]);
  const [shortcuts, setShortcuts] = useState(false);
  return (
    <>
      <a
        href="#content"
        className="sr-only z-50 bg-paper px-4 py-2 focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to the content
      </a>
      <div
        className={cx(
          "md:grid",
          compact ? "md:grid-cols-[3.5rem_minmax(0,1fr)]" : "md:grid-cols-[13rem_minmax(0,1fr)]",
        )}
      >
        <Rail compact={compact} onShortcuts={() => setShortcuts(true)} />
        <div className="min-w-0 pb-16 md:pb-0">
          <main id="content" tabIndex={-1} className="outline-none">
            {children}
          </main>
          {!compact && <AccountOnPhone />}
        </div>
      </div>
      <Shortcuts open={shortcuts} onOpen={setShortcuts} />
    </>
  );
}
