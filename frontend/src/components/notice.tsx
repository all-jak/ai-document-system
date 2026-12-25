import { CircleAlert, Highlighter } from "lucide-react";
import type { ReactNode } from "react";
import { cx } from "@/lib/cx";

const LOOKS = {
  wrong: { box: "border-wrong bg-wrong-wash", icon: CircleAlert, ink: "text-wrong" },
  look: { box: "border-marker-rule bg-marker-wash", icon: Highlighter, ink: "text-print" },
} as const;

/** A few words above what they are about: red for what went wrong, yellow for what needs a look. */
export function Notice({
  look,
  action,
  className,
  children,
  ...rest
}: {
  look: keyof typeof LOOKS;
  action?: ReactNode;
  className?: string;
  children: ReactNode;
  role?: "alert";
}) {
  const { box, icon: Icon, ink } = LOOKS[look];
  return (
    <div
      className={cx(
        "flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border px-4 py-3",
        box,
        className,
      )}
      {...rest}
    >
      <p className="flex min-w-0 flex-1 basis-80 items-start gap-2.5 text-print">
        <Icon aria-hidden size={17} strokeWidth={2} className={cx("mt-0.5 shrink-0", ink)} />
        <span className="min-w-0">{children}</span>
      </p>
      {action}
    </div>
  );
}
