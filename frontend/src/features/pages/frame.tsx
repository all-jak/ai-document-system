"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { type ReactNode, type RefObject, useEffect, useId, useRef, useState } from "react";
import { Button } from "@/components/button";
import { Hint } from "@/components/hint";
import { number } from "@/lib/format";

type Turning = {
  word: "page" | "sheet";
  /** Which one is shown, counted from 1. */
  at: number;
  of: number;
  onGo: (to: number) => void;
};

/** What surrounds a page or a sheet: which one it is, the way to the others, and some tools. */
export function Frame({
  beside = false,
  title,
  tools,
  scroller,
  children,
  ...turning
}: Turning & {
  /** Whether there is another one next to it. */
  beside?: boolean;
  title: ReactNode;
  tools?: ReactNode;
  scroller: RefObject<HTMLDivElement | null>;
  children: ReactNode;
}) {
  const { word, at, of, onGo } = turning;
  const frame = useRef<HTMLDivElement>(null);
  useArrows(turning, frame, beside);
  return (
    <div ref={frame} className="@container flex h-full min-h-0 flex-col">
      <div className="flex min-h-12 shrink-0 flex-wrap items-center gap-1 border-rule-strong border-b px-3 py-2">
        {(of > 1 || word === "page") && (
          <>
            <Hint text={`Previous ${word}`}>
              <Button
                look="quiet"
                size="small"
                icon={ChevronLeft}
                label={`Previous ${word}`}
                disabled={at <= 1}
                onClick={() => onGo(at - 1)}
              />
            </Hint>
            <Which {...turning} />
            <Hint text={`Next ${word}`}>
              <Button
                look="quiet"
                size="small"
                icon={ChevronRight}
                label={`Next ${word}`}
                disabled={at >= of}
                onClick={() => onGo(at + 1)}
              />
            </Hint>
          </>
        )}
        {title && (
          <div className="min-w-0 flex-1 basis-40 truncate px-2 text-ink-strong @max-md:order-last @max-md:whitespace-normal">
            {title}
          </div>
        )}
        {tools && <div className="ml-auto flex items-center gap-1">{tools}</div>}
      </div>
      <section
        ref={scroller}
        aria-label={`The ${word} itself`}
        // biome-ignore lint/a11y/noNoninteractiveTabindex: so that the keyboard can scroll it
        tabIndex={0}
        className="relative min-h-0 flex-1 overflow-auto -outline-offset-2"
      >
        {children}
      </section>
    </div>
  );
}

/** The number of the page or sheet that is shown. Another number leads to another one. */
function Which({ word, at, of, onGo }: Turning) {
  const id = useId();
  const [typed, setTyped] = useState<string | null>(null);

  function go() {
    const wanted = Math.trunc(Number(typed));
    if (typed && wanted >= 1) onGo(Math.min(wanted, of));
    setTyped(null);
  }

  return (
    <span className="flex items-center gap-1.5 whitespace-nowrap px-1 figures">
      <label htmlFor={id}>{word === "page" ? "Page" : "Sheet"}</label>
      <input
        id={id}
        type="number"
        min={1}
        max={of}
        value={typed ?? at}
        onChange={(event) => setTyped(event.target.value)}
        onFocus={(event) => event.target.select()}
        onBlur={go}
        onKeyDown={(event) => {
          if (event.key === "Enter") go();
          else if (event.key === "Escape") setTyped(null);
        }}
        style={{ width: `${number(of).length + 2}ch` }}
        className="h-7 rounded-box border border-rule-strong bg-paper text-center text-print pointer-coarse:text-md [appearance:textfield] hover:border-ink focus-visible:outline-offset-0 [&::-webkit-inner-spin-button]:appearance-none"
      />
      <span>of {number(of)}</span>
    </span>
  );
}

/**
 * Alt with an arrow turns the page, also while somebody is typing somewhere else. Of two frames
 * beside each other only the one with the focus turns.
 */
function useArrows(turning: Turning, frame: RefObject<HTMLElement | null>, beside: boolean) {
  const latest = useRef(turning);
  useEffect(() => {
    latest.current = turning;
  });
  useEffect(() => {
    function press(event: KeyboardEvent) {
      if (!event.altKey || (event.key !== "ArrowUp" && event.key !== "ArrowDown")) return;
      // There, these keys open a list of choices.
      if (event.target instanceof HTMLSelectElement) return;
      if (beside && !frame.current?.contains(event.target as Node)) return;
      event.preventDefault();
      const { at, of, onGo } = latest.current;
      const to = at + (event.key === "ArrowUp" ? -1 : 1);
      if (to >= 1 && to <= of) onGo(to);
    }
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  }, [frame, beside]);
}
