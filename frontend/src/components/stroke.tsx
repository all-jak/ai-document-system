import { cx } from "@/lib/cx";

/**
 * The stroke of a highlighter behind what is written in an input. It comes right before the input,
 * in the same `relative` box, with the same padding and the same letters.
 */
export function Stroke({ text, className }: { text: string; className?: string }) {
  if (!text) return null;
  return (
    <span
      aria-hidden
      className={cx("pointer-events-none absolute inset-0 flex items-center", className)}
    >
      <span className="swipe max-w-full">
        <span className="invisible block truncate">{text}</span>
      </span>
    </span>
  );
}
