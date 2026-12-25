"use client";

import { cx } from "@/lib/cx";
import { number } from "@/lib/format";

export type FilterOption<T extends string> = { value: T; text: string; count?: number };

/** Narrows the list below to one kind of entry. */
export function FilterTabs<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: readonly FilterOption<T>[];
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <fieldset className="flex min-w-0 gap-1 overflow-x-auto p-0.5">
      <legend className="sr-only">{label}</legend>
      {options.map((option) => {
        const chosen = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            aria-pressed={chosen}
            onClick={() => onChange(option.value)}
            className={cx(
              "flex h-8 shrink-0 items-center gap-1.5 rounded-box border px-3 transition-colors duration-150",
              chosen
                ? "border-ink-strong bg-ink-strong font-medium text-paper"
                : "border-transparent text-ink-strong hover:bg-rail",
            )}
          >
            <span className="max-w-72 truncate">{option.text}</span>{" "}
            {option.count !== undefined && (
              <span className={cx("text-sm figures", chosen ? "text-paper" : "text-ink")}>
                {number(option.count)}
              </span>
            )}
          </button>
        );
      })}
    </fieldset>
  );
}
