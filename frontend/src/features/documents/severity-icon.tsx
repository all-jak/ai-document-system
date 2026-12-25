import { CircleAlert, Highlighter, Info } from "lucide-react";
import type { Issue } from "@/lib/api/types";
import { cx } from "@/lib/cx";

const LOOKS = {
  error: { icon: CircleAlert, ink: "text-wrong" },
  warning: { icon: Highlighter, ink: "text-print" },
  info: { icon: Info, ink: "text-ink" },
} as const;

/** Red for what went wrong, a highlighter for what needs a look, green for what is good to know. */
export function SeverityIcon({ severity }: { severity: Issue["severity"] }) {
  const { icon: Icon, ink } = LOOKS[severity];
  return <Icon aria-hidden size={17} strokeWidth={2} className={cx("mt-0.5 shrink-0", ink)} />;
}
