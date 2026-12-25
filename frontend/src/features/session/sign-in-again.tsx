"use client";

import { AlertDialog } from "@base-ui/react/alert-dialog";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/button";
import { Logo } from "@/components/logo";
import { api, call } from "@/lib/api/client";
import { refused, renewed } from "./ended";
import { Credentials } from "./login-form";
import { useMe } from "./me";

/**
 * A session ends in the middle of whatever somebody was doing. This covers the page, so that
 * nobody else can read it, and leaves it as it was until the same person is back.
 */
export function SignInAgain() {
  const { email } = useMe();
  const client = useQueryClient();
  const router = useRouter();
  const [ended, setEnded] = useState(false);

  useEffect(() => {
    let asking = false;
    return refused.hear(async () => {
      if (asking) return;
      asking = true;
      // A refusal can also arrive late, when the same person is back already.
      const who = await call(api.GET("/v1/auth/me")).catch(() => null);
      asking = false;
      if (who?.email === email) renewed.tell();
      else setEnded(true);
    });
  }, [email]);

  // Somebody with several tabs open signs in only once.
  useEffect(() => {
    if (!ended) return;
    window.addEventListener("focus", refused.tell);
    return () => window.removeEventListener("focus", refused.tell);
  }, [ended]);

  useEffect(
    () =>
      renewed.hear(() => {
        setEnded(false);
        void client.invalidateQueries();
        // What this person may do can have changed as well.
        router.refresh();
      }),
    [client, router],
  );

  return (
    <AlertDialog.Root open={ended}>
      <AlertDialog.Portal>
        <AlertDialog.Popup
          initialFocus={false}
          className="fixed inset-0 z-60 grid items-center justify-items-center overflow-y-auto bg-ground px-6 py-12"
        >
          <div className="w-full max-w-sm">
            <p className="mb-10 flex items-center gap-2.5 font-semibold text-xl">
              <Logo size={32} /> AI Doc System
            </p>
            <AlertDialog.Title className="font-semibold text-2xl">Sign in again</AlertDialog.Title>
            <AlertDialog.Description className="mt-1 mb-6 text-ink-strong">
              Your session has ended. Your work is still here, and you can go on with it once you
              are signed in.
            </AlertDialog.Description>
            <Credentials email={email} onSignedIn={renewed.tell}>
              <Button look="quiet" onClick={() => location.assign("/login")}>
                Use another account
              </Button>
            </Credentials>
          </div>
        </AlertDialog.Popup>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}
