import {
  Check,
  CheckCheck,
  CircleSlash,
  CircleX,
  Clock,
  Highlighter,
  type LucideIcon,
  ScanText,
} from "lucide-react";
import type { DocumentStatus, ReviewStatus } from "@/lib/api/types";
import { cx } from "@/lib/cx";

type Tone = "look" | "read" | "person" | "wrong";
type Look = { text: string; icon: LucideIcon; tone: Tone };

export const DOCUMENT_STATUS: Record<DocumentStatus, Look> = {
  queued: { text: "Waiting to be read", icon: Clock, tone: "read" },
  processing: { text: "Being read", icon: ScanText, tone: "read" },
  needs_review: { text: "Needs review", icon: Highlighter, tone: "look" },
  completed: { text: "Done", icon: Check, tone: "read" },
  failed: { text: "Failed", icon: CircleX, tone: "wrong" },
};

export const INVOICE_STATUS: Record<ReviewStatus, Look> = {
  needs_review: { text: "Needs review", icon: Highlighter, tone: "look" },
  passed: { text: "Passed all checks", icon: Check, tone: "read" },
  approved: { text: "Approved", icon: CheckCheck, tone: "person" },
  rejected: { text: "Set aside", icon: CircleSlash, tone: "person" },
};

const TONES: Record<Tone, string> = {
  look: "swipe font-medium text-print",
  read: "text-ink-strong",
  person: "font-medium text-pen",
  wrong: "font-medium text-wrong",
};

export function Status({
  look,
  iconOnPhones = false,
  className,
}: {
  look: Look;
  /** For narrow tables: the words are only read out there. */
  iconOnPhones?: boolean;
  className?: string;
}) {
  const Icon = look.icon;
  return (
    <span
      className={cx(
        "flex w-fit items-center gap-1.5 whitespace-nowrap",
        TONES[look.tone],
        look.tone === "look" && "ml-1",
        className,
      )}
    >
      <Icon aria-hidden size={15} strokeWidth={2} className="shrink-0" />
      <span className={iconOnPhones ? "max-sm:sr-only" : undefined}>{look.text}</span>
    </span>
  );
}
