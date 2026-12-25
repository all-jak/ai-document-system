"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { Download, Search, SlidersHorizontal } from "lucide-react";
import Link from "next/link";
import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import { Button, buttonClass } from "@/components/button";
import { Empty, MoreButton, Sheet } from "@/components/list";
import { ProblemNote } from "@/components/problem-note";
import { exportAddress, searchQuery } from "@/lib/api/queries";
import { cx } from "@/lib/cx";
import { count, number } from "@/lib/format";
import { useQueryState, useTypedState } from "@/lib/use-query-state";
import { FilterSlip } from "./filter-slip";
import { FILTERS, filtersIn } from "./filters";
import { ResultBlanks, Results } from "./results";

/** Finds invoices and pages by a number, an amount, words, or a description. */
export function SearchScreen() {
  const [params, setParams] = useQueryState();
  const words = (params.get("q") ?? "").trim();
  const { filters, troubles } = filtersIn(params);
  const inUse = FILTERS.filter((name) => params.get(name)?.trim()).length;
  const found = useInfiniteQuery(searchQuery(words, filters));
  const hits = found.data?.pages.flatMap((page) => page.hits) ?? [];
  const [open, setOpen] = useState(false);

  function clear() {
    setParams(Object.fromEntries(FILTERS.map((name) => [name, null])));
  }

  return (
    // biome-ignore lint/a11y/noStaticElementInteractions: only listens to keys that its links and boxes get
    <div onKeyDown={walk} className="mx-auto flex max-w-7xl flex-col gap-5 px-4 py-6 sm:px-8">
      <header className="flex min-h-9 flex-wrap items-center justify-between gap-3">
        <h1 className="font-semibold text-2xl">Search</h1>
        {!words && hits.length > 0 && (
          <a href={exportAddress(filters)} download className={buttonClass()}>
            <Download aria-hidden size={17} strokeWidth={1.9} />
            Download as CSV
          </a>
        )}
      </header>

      <SearchBox />

      <div className="flex flex-col gap-2">
        <div className="md:hidden">
          <Button
            icon={SlidersHorizontal}
            aria-expanded={open}
            aria-controls="filters"
            onClick={() => setOpen(!open)}
          >
            {inUse ? `Filters (${inUse})` : "Filters"}
          </Button>
        </div>
        <div id="filters" className={cx("flex flex-col gap-2", !open && "max-md:hidden")}>
          <FilterSlip troubles={troubles} />
        </div>
      </div>

      <section aria-label="What was found" className="flex flex-col gap-3">
        <div
          className={cx(
            "flex min-h-7 flex-wrap items-center justify-between gap-x-4 gap-y-1",
            !found.isPending && !hits.length && "sr-only",
          )}
        >
          <p role="status">
            {hits.length
              ? summary(words, inUse > 0, hits.length, found.hasNextPage)
              : found.isSuccess && "Nothing found"}
          </p>
          {inUse > 0 && hits.length > 0 && (
            <Button look="quiet" size="small" onClick={clear}>
              Clear the filters
            </Button>
          )}
        </div>
        {found.isError && !hits.length ? (
          <ProblemNote error={found.error} onRetry={() => void found.refetch()} />
        ) : (
          <Sheet>
            {found.isPending ? (
              <ResultBlanks />
            ) : hits.length ? (
              <>
                <Results hits={hits} faded={found.isPlaceholderData} />
                <MoreButton query={found} what="results" />
              </>
            ) : (
              <Nothing words={words} filtered={inUse > 0} onClear={clear} />
            )}
          </Sheet>
        )}
      </section>
    </div>
  );
}

function SearchBox() {
  const box = useRef<HTMLInputElement>(null);
  const [text, setText] = useTypedState("q");

  // Whoever comes here to search can start to type. On a phone, that would open the keyboard.
  useEffect(() => {
    if (!location.search && matchMedia("(pointer: fine)").matches) box.current?.focus();
  }, []);

  return (
    <div className="flex flex-col gap-1.5">
      <label className="flex h-12 items-center gap-3 rounded-box border border-rule-strong bg-paper px-4 focus-within:outline-2 focus-within:outline-ink-strong">
        <Search aria-hidden size={20} className="shrink-0 text-ink" />
        <span className="sr-only">Search</span>
        <input
          ref={box}
          data-search-box
          type="search"
          value={text}
          maxLength={300}
          autoComplete="off"
          placeholder="Invoice number, amount, supplier, or what was bought"
          aria-describedby="search-help"
          onChange={(event) => setText(event.target.value)}
          className="h-full w-full min-w-0 bg-transparent text-lg text-print outline-none focus-visible:outline-none"
        />
      </label>
      <p id="search-help" className="text-sm">
        What was bought can be described in other words or another language. Put words in quotes to
        find exactly these.
      </p>
    </div>
  );
}

/** The arrow keys go from the box to the results, and from one to the next. */
function walk(event: KeyboardEvent<HTMLElement>) {
  if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
  const stops = event.currentTarget.querySelectorAll<HTMLElement>(
    "[data-search-box], [data-result]",
  );
  const at = [...stops].indexOf(event.target as HTMLElement);
  if (at < 0) return;
  event.preventDefault();
  stops[at + (event.key === "ArrowDown" ? 1 : -1)]?.focus();
}

function summary(words: string, filtered: boolean, shown: number, more: boolean): string {
  if (!words && !filtered) return "All invoices, latest uploads first";
  const [what, order] = words ? ["result", "best first"] : ["invoice", "latest uploads first"];
  if (more) return `More than ${number(shown)} ${what}s, ${order}`;
  return shown === 1 ? `1 ${what}` : `${count(shown, what)}, ${order}`;
}

function Nothing({
  words,
  filtered,
  onClear,
}: {
  words: string;
  filtered: boolean;
  onClear: () => void;
}) {
  if (filtered) {
    return (
      <Empty
        title={words ? `Nothing found for “${words}”` : "No invoice passes these filters"}
        action={<Button onClick={onClear}>Clear the filters</Button>}
      >
        <p>There may be something outside of the filters that are set above.</p>
      </Empty>
    );
  }
  if (words) {
    return (
      <Empty title={`Nothing found for “${words}”`}>
        <p>
          Check the spelling of names and numbers, or describe what was bought in other words. A
          file can be found as soon as all of it has been read.
        </p>
      </Empty>
    );
  }
  return (
    <Empty
      title="No invoices yet"
      action={
        <Link href="/" className={buttonClass()}>
          Go to the inbox
        </Link>
      }
    >
      <p>Every invoice can be found here as soon as its file has been read.</p>
    </Empty>
  );
}
