"use client";

import { Tabs as Base } from "@base-ui/react/tabs";
import type { ReactNode } from "react";
import { number } from "@/lib/format";

/** Different views of the same thing, one at a time. Narrowing a list is what FilterTabs are for. */
export const Tabs = Base.Root;
export const TabPanel = Base.Panel;

export function TabList({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Base.List
      aria-label={label}
      className="relative flex gap-6 overflow-x-auto border-rule-strong border-b"
    >
      {children}
      <Base.Indicator className="absolute bottom-0 left-0 h-0.75 w-(--active-tab-width) translate-x-(--active-tab-left) bg-ink-strong transition-[translate,width] duration-200 ease-out" />
    </Base.List>
  );
}

export function Tab({
  value,
  count,
  children,
}: {
  value: string;
  count?: number;
  children: ReactNode;
}) {
  return (
    <Base.Tab
      value={value}
      className="flex h-10 shrink-0 items-center gap-1.5 font-medium text-md -outline-offset-2 transition-colors duration-150 hover:text-print data-active:text-print"
    >
      {children}
      {count !== undefined && <span className="font-normal text-ink figures">{number(count)}</span>}
    </Base.Tab>
  );
}
