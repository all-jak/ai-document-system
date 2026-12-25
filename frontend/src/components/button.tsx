import { LoaderCircle, type LucideIcon } from "lucide-react";
import type { ComponentProps, KeyboardEvent, ReactNode } from "react";
import { cx } from "@/lib/cx";

type Look = "solid" | "plain" | "quiet" | "danger";
type Size = "normal" | "small";

const LOOKS: Record<Look, string> = {
  solid:
    "bg-press text-paper hover:bg-press-strong active:bg-ink-strong disabled:bg-rule disabled:text-ink aria-busy:bg-press-strong",
  plain:
    "border border-rule-strong bg-paper text-ink-strong hover:bg-wash hover:border-ink active:bg-ground disabled:border-rule disabled:bg-wash disabled:text-ink",
  quiet:
    "text-ink-strong hover:bg-rail/60 active:bg-rail disabled:bg-transparent disabled:text-rule-strong",
  danger:
    "border border-wrong bg-paper text-wrong hover:bg-wrong-wash active:bg-wrong active:text-paper disabled:border-rule disabled:bg-wash disabled:text-ink",
};

const SIZES: Record<Size, string> = {
  normal: "h-9 px-3.5 gap-2",
  small: "h-7 px-2.5 gap-1.5 text-sm",
};

export function buttonClass({
  look = "plain",
  size = "normal",
  square = false,
}: {
  look?: Look;
  size?: Size;
  square?: boolean;
} = {}): string {
  return cx(
    "inline-flex shrink-0 items-center justify-center whitespace-nowrap rounded-box font-medium",
    "transition-colors duration-150 select-none",
    LOOKS[look],
    SIZES[size],
    square && (size === "normal" ? "w-9 px-0" : "w-7 px-0"),
  );
}

type ButtonProps = Omit<ComponentProps<"button">, "children"> & {
  look?: Look;
  size?: Size;
  icon?: LucideIcon;
  /** Waiting for an answer. Can't be pressed again meanwhile. */
  busy?: boolean;
} & (
    | { children: ReactNode; label?: undefined }
    /** For a button that is only an icon. */
    | { children?: undefined; label: string }
  );

export function Button({
  look,
  size = "normal",
  icon,
  busy = false,
  children,
  label,
  className,
  disabled,
  type = "button",
  onKeyDown,
  ...rest
}: ButtonProps) {
  const Icon = busy ? LoaderCircle : icon;

  /** A browser presses a button again and again for as long as Enter is held. */
  function press(event: KeyboardEvent<HTMLButtonElement>) {
    if (event.repeat && event.key === "Enter") event.preventDefault();
    onKeyDown?.(event);
  }

  return (
    <button
      type={type}
      className={cx(buttonClass({ look, size, square: !children }), className)}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      aria-label={label}
      onKeyDown={press}
      {...rest}
    >
      {Icon && (
        <Icon
          aria-hidden
          size={size === "normal" ? 17 : 15}
          strokeWidth={1.9}
          className={cx("shrink-0", busy && "animate-turning")}
        />
      )}
      {children}
    </button>
  );
}
