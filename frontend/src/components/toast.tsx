"use client";

import { Toast } from "@base-ui/react/toast";
import { CircleAlert, X } from "lucide-react";
import type { ReactNode } from "react";
import { Button } from "./button";

export type ToastAction = { label: string; onClick: () => void };

const manager = Toast.createToastManager<{ action?: ToastAction }>();

/** Says briefly that something was done, and offers to take it back. */
export function tell(title: string, action?: ToastAction): void {
  manager.add({ title, timeout: action ? 8000 : 4000, data: { action } });
}

/** Says that something did not work. Stays a little longer. */
export function warn(title: string): void {
  manager.add({ title, type: "problem", priority: "high", timeout: 10_000 });
}

export function Toasts({ children }: { children: ReactNode }) {
  return (
    <Toast.Provider toastManager={manager} limit={3}>
      {children}
      <Toast.Portal>
        {/* High enough to leave the buttons at the foot of the page free. */}
        <Toast.Viewport className="fixed right-4 bottom-34 z-50 flex w-[calc(100vw-2rem)] max-w-sm flex-col gap-2 md:bottom-20">
          <ToastList />
        </Toast.Viewport>
      </Toast.Portal>
    </Toast.Provider>
  );
}

function ToastList() {
  const { toasts, close } = Toast.useToastManager<{ action?: ToastAction }>();
  return toasts.map((toast) => {
    const action = toast.data?.action;
    return (
      <Toast.Root
        key={toast.id}
        toast={toast}
        className="rounded-box bg-ink-strong text-paper shadow-above transition-[opacity,translate] duration-200 ease-out data-ending-style:opacity-0 data-limited:hidden data-starting-style:translate-y-2 data-starting-style:opacity-0"
      >
        <Toast.Content className="flex items-center gap-3 py-2 pr-2 pl-3.5">
          {toast.type === "problem" && <CircleAlert aria-hidden size={18} className="shrink-0" />}
          <Toast.Title className="min-w-0 flex-1 py-1 font-medium" />
          {action && (
            <Button
              size="small"
              onClick={() => {
                action.onClick();
                close(toast.id);
              }}
            >
              {action.label}
            </Button>
          )}
          <Toast.Close
            aria-label="Close this message"
            className="grid size-7 place-items-center rounded-box hover:bg-press"
          >
            <X aria-hidden size={16} />
          </Toast.Close>
        </Toast.Content>
      </Toast.Root>
    );
  });
}
