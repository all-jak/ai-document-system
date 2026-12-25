import { cx } from "@/lib/cx";
import { amount } from "@/lib/format";

/** An amount with its currency, so that a column of them lines up on the right. */
export function Money({
  value,
  currency,
  className,
}: {
  value: string | null;
  currency: string | null;
  className?: string;
}) {
  if (value === null) return null;
  return (
    <span className={cx("whitespace-nowrap figures", className)}>
      {amount(value, currency)}{" "}
      <span className="ml-0.5 inline-block w-7 text-left text-ink text-xs">{currency}</span>
    </span>
  );
}
