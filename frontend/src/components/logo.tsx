/** A box of a form, a highlighter swipe, and somebody's tick. */
export function Logo({ size = 26 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <rect
        x="1.75"
        y="3.75"
        width="20.5"
        height="16.5"
        rx="1"
        className="fill-paper stroke-ink-strong"
        strokeWidth="1.5"
      />
      <path d="M5 8h7" className="stroke-ink-strong" strokeWidth="1.75" />
      <path d="M4.5 14.8 11.5 14.2" className="stroke-marker" strokeWidth="5" />
      <path
        d="m11.5 13.8 2.6 2.7 5-7"
        className="stroke-pen"
        strokeWidth="2.1"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
