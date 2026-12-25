import { RotateCw } from "lucide-react";
import { isProblem } from "@/lib/api/client";
import { Button } from "./button";
import { Notice } from "./notice";

export function messageOf(error: unknown): string {
  return isProblem(error) ? error.message : "Something went wrong on this page.";
}

/** Says what went wrong where it went wrong, and offers to try again. */
export function ProblemNote({
  error,
  onRetry,
  retry = "Try again",
  busy = false,
  className,
}: {
  error: unknown;
  onRetry?: () => void;
  retry?: string;
  busy?: boolean;
  className?: string;
}) {
  return (
    <Notice
      look="wrong"
      role="alert"
      className={className}
      action={
        onRetry && (
          <Button size="small" icon={RotateCw} busy={busy} onClick={onRetry}>
            {retry}
          </Button>
        )
      }
    >
      {messageOf(error)}
    </Notice>
  );
}
