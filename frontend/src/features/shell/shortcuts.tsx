"use client";

import { Dialog } from "@base-ui/react/dialog";
import { X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useId } from "react";
import { Button } from "@/components/button";
import { turnSingleKeys, useAreSingleKeysOn, useSingleKeys } from "./single-keys";

const GROUPS = [
  {
    title: "Everywhere",
    keys: [
      ["/", "Search"],
      ["?", "Show this list"],
    ],
  },
  {
    title: "While reviewing",
    keys: [
      ["Enter", "The value is right, go to the next one to check"],
      ["Ctrl Enter", "Approve and open the next invoice"],
      ["Ctrl S", "Save and stay"],
      ["Alt ↑", "Page back"],
      ["Alt ↓", "Page forward"],
      ["Esc", "Undo what was typed in this box"],
    ],
  },
  {
    title: "In a cross-check, with both originals open",
    keys: [
      ["J", "Next invoice"],
      ["K", "Previous invoice"],
    ],
  },
] as const;

export function Shortcuts({ open, onOpen }: { open: boolean; onOpen: (open: boolean) => void }) {
  const router = useRouter();
  const areOn = useAreSingleKeysOn();
  const hint = useId();

  useSingleKeys({
    "/": () => {
      const box = document.querySelector<HTMLInputElement>("[data-search-box]");
      if (box) box.focus();
      else router.push("/search");
    },
    "?": () => onOpen(true),
  });

  return (
    <Dialog.Root open={open} onOpenChange={onOpen}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-ink-strong/45 transition-opacity duration-150 data-ending-style:opacity-0 data-starting-style:opacity-0" />
        <Dialog.Popup className="fixed top-1/2 left-1/2 z-50 max-h-[calc(100dvh-2rem)] w-[calc(100vw-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-box bg-paper p-6 shadow-above transition-opacity duration-150 data-ending-style:opacity-0 data-starting-style:opacity-0">
          <div className="flex items-start justify-between gap-4">
            <Dialog.Title className="font-semibold text-lg">Keyboard shortcuts</Dialog.Title>
            <Dialog.Close render={<Button look="quiet" size="small" icon={X} label="Close" />} />
          </div>
          {GROUPS.map((group) => (
            <section key={group.title} className="mt-5">
              <h3 className="mb-1 font-semibold">{group.title}</h3>
              <dl>
                {group.keys.map(([keys, meaning]) => (
                  <div
                    key={keys}
                    className="flex items-center justify-between gap-4 border-rule border-t py-2"
                  >
                    <dt className="order-2 flex shrink-0 gap-1">
                      {keys.split(" ").map((key) => (
                        <kbd
                          key={key}
                          className="min-w-6 rounded-box border border-rule-strong bg-wash px-1.5 py-0.5 text-center font-sans text-ink-strong text-xs"
                        >
                          {key}
                        </kbd>
                      ))}
                    </dt>
                    <dd>{meaning}</dd>
                  </div>
                ))}
              </dl>
            </section>
          ))}
          <div className="mt-5 flex gap-2.5 border-rule-strong border-t pt-4">
            <input
              id={`${hint}-choice`}
              type="checkbox"
              checked={areOn}
              onChange={(event) => turnSingleKeys(event.target.checked)}
              aria-describedby={hint}
              className="mt-1 size-4 shrink-0 accent-press"
            />
            <div>
              <label htmlFor={`${hint}-choice`} className="font-medium text-print">
                Use the shortcuts with a single key
              </label>
              <p id={hint}>
                Turn them off if such keys are pressed by mistake, for example by speech input. The
                others go on working.
              </p>
            </div>
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
