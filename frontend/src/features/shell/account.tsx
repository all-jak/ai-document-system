"use client";

import { useMutation } from "@tanstack/react-query";
import { Keyboard, LogOut } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/button";
import { Confirm } from "@/components/confirm";
import { Hint } from "@/components/hint";
import { messageOf } from "@/components/problem-note";
import { warn } from "@/components/toast";
import { forgetAll, useUnsaved } from "@/features/review/use-draft";
import { nameOf } from "@/features/review/use-review";
import { useLeave, useMe } from "@/features/session/me";
import { isOnItsWay } from "@/features/upload/queue";
import { useUploads } from "@/features/upload/uploads";
import { api, call, isProblem } from "@/lib/api/client";
import type { InvoiceDetail, Role } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { count, listing } from "@/lib/format";

const ROLES: Record<Role, string> = {
  viewer: "Can look things up",
  reviewer: "Can review invoices",
  admin: "Administrator",
};

/** The button for it, and a question first if something would be lost. */
function SignOut({ side }: { side?: "right" | "top" }) {
  const unsaved = useUnsaved();
  const files = useUploads().items.filter(isOnItsWay).length;
  const leave = useLeave();
  const [asking, setAsking] = useState(false);
  const out = useMutation({
    mutationFn: endSession,
    onSuccess: () => {
      forgetAll();
      leave();
    },
    onError: (error) => {
      setAsking(false);
      warn(`You are still signed in. ${messageOf(error)}`);
    },
  });
  const button = {
    look: "quiet",
    icon: LogOut,
    busy: out.isPending,
    onClick: () => (unsaved.length || files ? setAsking(true) : out.mutate()),
  } as const;

  return (
    <>
      {side ? (
        <Hint text="Sign out" side={side}>
          <Button {...button} label="Sign out" />
        </Hint>
      ) : (
        <Button {...button}>Sign out</Button>
      )}
      <Confirm
        open={asking}
        onClose={() => setAsking(false)}
        onConfirm={() => out.mutate()}
        busy={out.isPending}
        title="Sign out now?"
        action="Sign out"
      >
        {unsaved.length > 0 && (
          <p>Your changes to {namesOf(unsaved)} aren’t saved and would be lost.</p>
        )}
        {files > 0 && (
          <p>
            {count(files, "file")} {files === 1 ? "hasn’t" : "haven’t"} been uploaded yet and would
            be left out.
          </p>
        )}
      </Confirm>
    </>
  );
}

async function endSession(): Promise<void> {
  try {
    await call(api.POST("/v1/auth/logout"));
  } catch (error) {
    // It had ended by itself.
    if (!isProblem(error) || error.status !== 401) throw error;
  }
}

function namesOf(invoices: readonly InvoiceDetail[]): string {
  return invoices.length > 3 ? count(invoices.length, "invoice") : listing(invoices.map(nameOf));
}

function Person() {
  const me = useMe();
  return (
    <div className="min-w-0 flex-1 py-1">
      <p className="truncate font-medium">{me.name}</p>
      <p className="truncate text-ink-strong text-xs">{ROLES[me.role]}</p>
    </div>
  );
}

/** At the foot of the rail. */
export function Account({ compact, onShortcuts }: { compact: boolean; onShortcuts: () => void }) {
  const side = compact ? "right" : "top";
  return (
    <div
      className={cx(
        "hidden border-rule-strong border-t p-2 md:flex",
        compact ? "flex-col items-center gap-1" : "items-center gap-0.5 pl-4",
      )}
    >
      {!compact && <Person />}
      <Hint text="Keyboard shortcuts" side={side}>
        <Button look="quiet" icon={Keyboard} label="Keyboard shortcuts" onClick={onShortcuts} />
      </Hint>
      <SignOut side={side} />
    </div>
  );
}

/** At the end of each page on a phone, where the bar has no room for it. */
export function AccountOnPhone() {
  return (
    <footer className="flex items-center gap-4 border-rule border-t px-4 py-3 md:hidden">
      <Person />
      <SignOut />
    </footer>
  );
}
