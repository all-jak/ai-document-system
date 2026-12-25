import type { ComponentProps, ReactNode } from "react";
import { cx } from "@/lib/cx";

export type Tone = "plain" | "look" | "person" | "wrong";

const TONES: Record<Tone, string> = {
  plain: "bg-paper",
  look: "bg-marker-wash",
  person: "bg-paper",
  wrong: "bg-wrong-wash",
};

/** Boxes of a printed form, side by side with one thin rule between them. */
export function Slip({ className, ...rest }: ComponentProps<"div">) {
  return (
    <div
      className={cx("grid gap-px border border-rule-strong bg-rule-strong", className)}
      {...rest}
    />
  );
}

/**
 * One box: a small label in the ink of the form along its upper edge, and what was filled in
 * below, or beside it in a column of amounts. While something in it has the focus, the box itself
 * carries the outline.
 */
export function SlipBox({
  label,
  htmlFor,
  aside,
  tone = "plain",
  active = false,
  row = false,
  className,
  children,
  ...rest
}: Omit<ComponentProps<"div">, "children"> & {
  label: ReactNode;
  htmlFor?: string;
  /** Beside the label, on the right: what is known about the value. */
  aside?: ReactNode;
  tone?: Tone;
  active?: boolean;
  row?: boolean;
  children: ReactNode;
}) {
  const Label = htmlFor ? "label" : "span";
  return (
    <div
      className={cx(
        "relative flex min-w-0",
        row ? "min-h-9 flex-wrap items-center gap-x-2 pl-3" : "flex-col px-3 pt-1.5 pb-2",
        "focus-within:z-10 focus-within:outline-2 focus-within:outline-ink-strong",
        active && "z-10 outline-2 outline-ink-strong",
        TONES[tone],
        className,
      )}
      {...rest}
    >
      <span
        className={cx(
          "flex min-h-4 items-baseline gap-2 text-ink text-xs",
          !row && "justify-between",
        )}
      >
        <Label htmlFor={htmlFor} className="shrink-0">
          {label}
        </Label>
        {aside}
      </span>
      {children}
    </div>
  );
}

/** What goes inside a box. The box shows the focus, so the input itself doesn't. */
export const slipInput =
  "relative w-full min-w-0 bg-transparent py-0.5 text-md text-print outline-none focus-visible:outline-none";

/** Added for a choice. The browser draws it with a margin of its own, which the label hasn't. */
export const slipSelect =
  "-ml-1 disabled:cursor-default disabled:appearance-none disabled:pl-1 disabled:opacity-100";

const COMMON = ["EUR", "USD", "GBP", "CHF", "INR", "JPY"];

/** The currencies to choose from, the usual ones first. */
export function CurrencyOptions({ codes }: { codes: readonly string[] }) {
  return (
    <>
      <optgroup label="Common">
        {COMMON.filter((code) => codes.includes(code)).map((code) => (
          <option key={code}>{code}</option>
        ))}
      </optgroup>
      <optgroup label="All others">
        {codes
          .filter((code) => !COMMON.includes(code))
          .map((code) => (
            <option key={code}>{code}</option>
          ))}
      </optgroup>
    </>
  );
}
