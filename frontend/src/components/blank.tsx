import { cx } from "@/lib/cx";

/** The empty place of something that is still loading. */
export function Blank({ className }: { className?: string }) {
  return (
    <span aria-hidden className={cx("block animate-waiting rounded-box bg-rail", className)} />
  );
}

/** Tells someone who can't see the empty places what is going on. */
export function Loading({ what }: { what: string }) {
  return (
    <span role="status" className="sr-only">
      Loading {what}
    </span>
  );
}
