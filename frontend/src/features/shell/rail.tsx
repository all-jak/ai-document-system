"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  ArrowLeftRight,
  ClipboardCheck,
  Inbox,
  type LucideIcon,
  PenLine,
  Search,
} from "lucide-react";
import type { Route } from "next";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect } from "react";
import { Hint } from "@/components/hint";
import { Logo } from "@/components/logo";
import { tell } from "@/components/toast";
import { usePolling } from "@/features/live/live";
import { useUnsaved } from "@/features/review/use-draft";
import { nameOf } from "@/features/review/use-review";
import { isOnItsWay } from "@/features/upload/queue";
import { useUploads } from "@/features/upload/uploads";
import { statsQuery } from "@/lib/api/queries";
import { cx } from "@/lib/cx";
import { count, number } from "@/lib/format";
import { Account } from "./account";

type Place = { href: Route; text: string; icon: LucideIcon; also?: string };

const PLACES: readonly Place[] = [
  { href: "/", text: "Inbox", icon: Inbox, also: "/documents" },
  { href: "/review", text: "Review", icon: ClipboardCheck },
  { href: "/search", text: "Search", icon: Search },
  { href: "/cross-check", text: "Cross-check", icon: ArrowLeftRight },
  { href: "/activity", text: "Activity", icon: Activity },
];

function isWithin(path: string, place: Place): boolean {
  if (place.href === "/") return path === "/" || path.startsWith("/documents");
  return path === place.href || path.startsWith(`${place.href}/`);
}

/**
 * The way around: a rail at the side, only icons while an invoice is under review, and a bar at
 * the bottom edge on a phone.
 */
export function Rail({ compact, onShortcuts }: { compact: boolean; onShortcuts: () => void }) {
  const path = usePathname();
  const stats = useQuery({ ...statsQuery, refetchInterval: usePolling(true) && 15_000 });
  const waiting = stats.data?.records.needs_review ?? 0;

  return (
    <header
      className={cx(
        "fixed inset-x-0 bottom-0 z-30 flex border-rule-strong border-t bg-rail",
        "md:sticky md:inset-auto md:top-0 md:h-dvh md:flex-col md:border-t-0 md:border-r",
      )}
    >
      <Link
        href="/"
        className={cx(
          "hidden h-16 items-center gap-2.5 font-semibold text-lg md:flex",
          compact ? "justify-center" : "px-4",
        )}
      >
        <Logo />
        <span className={compact ? "sr-only" : undefined}>AI Doc System</span>
      </Link>

      <nav aria-label="Main" className="flex-1 md:px-2">
        <ul className="flex justify-around md:flex-col md:gap-0.5">
          {PLACES.map((place) => (
            <Entry key={place.href} {...place} compact={compact} here={isWithin(path, place)}>
              {place.href === "/review" && waiting > 0 && (
                <>
                  <span className="swipe text-print figures">{number(waiting)}</span>
                  <span className="sr-only"> waiting</span>
                </>
              )}
            </Entry>
          ))}
          <UnsavedWork compact={compact} />
        </ul>
      </nav>

      <UploadsAtWork compact={compact} />
      <Account compact={compact} onShortcuts={onShortcuts} />
    </header>
  );
}

function Entry({
  href,
  text,
  hint = text,
  icon: Icon,
  compact,
  here = false,
  className,
  children,
}: {
  href: Route;
  text: string;
  /** For the rail with only icons. */
  hint?: string;
  icon: LucideIcon;
  compact: boolean;
  here?: boolean;
  className?: string;
  /** A small mark beside the name. */
  children?: ReactNode;
}) {
  const link = (
    <Link
      href={href}
      aria-current={here ? "page" : undefined}
      className={cx(
        "relative flex h-14 flex-col items-center justify-center gap-1 rounded-box px-1 text-xs transition-colors duration-150",
        "md:h-9 md:flex-row md:text-base",
        compact ? "md:justify-center" : "md:justify-start md:gap-2.5 md:px-2.5",
        here ? "bg-paper font-semibold" : "hover:bg-rail-strong",
        className,
      )}
    >
      <Icon aria-hidden size={18} strokeWidth={here ? 2.2 : 1.8} />
      <span className={cx(compact && "md:sr-only")}>{text}</span>
      {children && (
        <span
          className={cx(
            "absolute top-1 left-1/2 ml-3 text-xs leading-4",
            compact ? "md:top-0 md:ml-1.5" : "md:static md:mr-1.5 md:ml-auto",
          )}
        >
          {children}
        </span>
      )}
    </Link>
  );
  return (
    <li>
      {compact ? (
        <Hint text={hint} side="right">
          {link}
        </Hint>
      ) : (
        link
      )}
    </li>
  );
}

/** Changes stay while somebody looks at something else. This says so, and leads back to them. */
function UnsavedWork({ compact }: { compact: boolean }) {
  const path = usePathname();
  const router = useRouter();
  const elsewhere = useUnsaved().filter(({ id }) => path !== `/review/${id}`);
  const last = elsewhere.at(-1);
  const name = last && nameOf(last);
  const href = last && (`/review/${last.id}` as Route);

  useEffect(() => {
    if (!href) return;
    tell(`Your changes to ${name} aren’t saved yet.`, {
      label: "Go back to them",
      onClick: () => router.push(href),
    });
  }, [href, name, router]);

  if (!href) return null;
  const what =
    elsewhere.length > 1 ? `${count(elsewhere.length, "invoice")}, last to ${name}` : name;
  return (
    <Entry
      href={href}
      text="Unsaved"
      hint={`Unsaved changes to ${what}`}
      icon={PenLine}
      compact={compact}
      className="text-pen"
    >
      <span aria-hidden className="font-semibold figures">
        {number(elsewhere.length)}
      </span>
      <span className="sr-only">: changes to {what}</span>
    </Entry>
  );
}

/** Uploads go on in the background, so there is a sign of them on every page. */
function UploadsAtWork({ compact }: { compact: boolean }) {
  const { items } = useUploads();
  const left = items.filter(isOnItsWay).length;
  if (!left) return null;
  return (
    <Link
      href="/"
      className={cx(
        "hidden text-ink-strong text-sm underline md:block",
        compact ? "px-1 py-2 text-center" : "px-4 py-3",
      )}
    >
      {compact ? number(left) : `Uploading, ${count(left, "file")} left`}
      {compact && <span className="sr-only"> files left to upload</span>}
    </Link>
  );
}
