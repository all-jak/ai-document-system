"use client";

import { AlertDialog } from "@base-ui/react/alert-dialog";
import { type ReactNode, useEffect, useRef } from "react";
import { useGuard } from "@/lib/use-guard";
import { Button } from "./button";

type Question = {
  onClose: () => void;
  onConfirm: () => void;
  title: string;
  children: ReactNode;
  action: string;
  busy?: boolean;
};

/** Asks before something that can't be taken back. */
export function Confirm({ open, ...question }: Question & { open: boolean }) {
  return (
    <AlertDialog.Root open={open} onOpenChange={(next) => !next && question.onClose()}>
      <AlertDialog.Portal>
        <AlertDialog.Backdrop className="fixed inset-0 z-40 bg-ink-strong/45 transition-opacity duration-150 data-ending-style:opacity-0 data-starting-style:opacity-0" />
        <AlertDialog.Popup className="fixed top-1/2 left-1/2 z-50 w-[calc(100vw-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-box bg-paper p-6 shadow-above transition-opacity duration-150 data-ending-style:opacity-0 data-starting-style:opacity-0">
          <Content key={question.title} {...question} />
        </AlertDialog.Popup>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}

/** Another question starts over, even if it comes up in the same dialog. */
function Content({ onClose, onConfirm, title, children, action, busy = false }: Question) {
  const cancel = useRef<HTMLButtonElement>(null);
  const guard = useGuard(title);
  useEffect(() => cancel.current?.focus(), []);
  return (
    <>
      <AlertDialog.Title className="font-semibold text-lg">{title}</AlertDialog.Title>
      <AlertDialog.Description render={<div />} className="mt-2 max-w-prose text-ink-strong">
        {children}
      </AlertDialog.Description>
      <div className="mt-6 flex justify-end gap-2">
        <Button ref={cancel} onClick={onClose}>
          Cancel
        </Button>
        <Button look="danger" busy={busy} onClick={() => guard.isMeant() && onConfirm()}>
          {action}
        </Button>
      </div>
    </>
  );
}
