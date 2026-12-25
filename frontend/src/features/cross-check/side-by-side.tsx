import type { ReactNode } from "react";
import { cx } from "@/lib/cx";
import type { Parts } from "./compared";

/**
 * A table with one column for each side, and one for what is between them. On a phone each row
 * takes two lines: what it is about and the difference, and below that the two sides.
 */
export function SideBySide({
  label,
  what,
  left,
  right,
  className,
  children,
}: {
  label: string;
  /** What the rows are about. */
  what: string;
  left: string;
  right: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <table aria-label={label} className={cx("w-full table-fixed max-md:block", className)}>
      <thead className="border-rule-strong border-b max-md:block">
        <tr className={row}>
          <th scope="col" className={cx(head, "text-left max-md:sr-only md:pl-4")}>
            {what}
          </th>
          <th scope="col" className={cx(head, side)}>
            {left}
          </th>
          <th scope="col" className={cx(head, side)}>
            {right}
          </th>
          <th scope="col" className={cx(head, "text-right max-md:sr-only md:w-40 md:pr-4")}>
            Difference
          </th>
        </tr>
      </thead>
      {children}
    </table>
  );
}

const row = "max-md:grid max-md:grid-cols-2 max-md:gap-x-4 max-md:px-4";
const head = "py-2 align-bottom font-normal text-ink text-xs md:px-3";
const side = "break-words text-right md:w-[26%]";
const cell = "align-baseline md:px-3 md:py-1";

export function Line({
  label,
  group = false,
  left,
  right,
  gap,
}: {
  label: ReactNode;
  /** Whether the lines below belong to this one. */
  group?: boolean;
  left: ReactNode;
  right: ReactNode;
  gap?: ReactNode;
}) {
  return (
    <tr className={cx(row, "max-md:py-1")}>
      <th scope={group ? "rowgroup" : "row"} className={cx(cell, "text-left font-normal md:pl-4")}>
        {label}
      </th>
      <td className={cx(cell, "min-w-0 break-words text-right max-md:row-start-2")}>{left}</td>
      <td className={cx(cell, "min-w-0 break-words text-right max-md:row-start-2")}>{right}</td>
      <td className={cx(cell, "text-right max-md:col-start-2 max-md:row-start-1 md:pr-4")}>
        {gap}
      </td>
    </tr>
  );
}

/** What stands under an amount ends where the amount does, before its currency. */
export const underAmount = "block pr-8.5";

export function Marked({ parts: [start, middle, end] }: { parts: Parts }) {
  return (
    <>
      {start}
      {middle && <mark className="rounded-box bg-wrong-wash text-wrong">{middle}</mark>}
      {end}
    </>
  );
}

export function Gap({ children }: { children: ReactNode }) {
  return <span className="font-medium text-wrong figures">{children}</span>;
}
