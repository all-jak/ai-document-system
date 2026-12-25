"use client";

import { type QueryKey, useQueryClient } from "@tanstack/react-query";
import { createContext, type ReactNode, useContext, useEffect, useState } from "react";
import { applyNews, EVERYTHING_LIVE } from "./apply";
import type { News } from "./progress";

const Connected = createContext(false);

/** How often to ask while there is no live connection. */
const POLL_MS = 5_000;
const GATHER_MS = 200;
/** A thousand files finishing one after the other must not mean a thousand questions. */
const REFRESH_MS = 2_000;
const REST_MS = 60_000;

/** For queries about work in progress: ask regularly, but only while nobody tells us. */
export function usePolling(active: boolean): number | false {
  const connected = useContext(Connected);
  return active && !connected ? POLL_MS : false;
}

/** Keeps one connection to the server open and brings the page up to date with what it says. */
export function LiveUpdates({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    let source: EventSource | undefined;
    let again: ReturnType<typeof setTimeout> | undefined;
    let rest: ReturnType<typeof setTimeout> | undefined;
    let gather: ReturnType<typeof setTimeout> | undefined;
    let refreshing: ReturnType<typeof setTimeout> | undefined;
    let pause = 2_000;
    const waiting = new Map<string, News>();
    const outdated = new Map<string, QueryKey>();

    function refresh(keys: readonly QueryKey[]) {
      for (const key of keys) outdated.set(JSON.stringify(key), key);
      if (!refreshing && outdated.size) flush();
    }

    function flush() {
      for (const queryKey of outdated.values()) void client.invalidateQueries({ queryKey });
      outdated.clear();
      hold();
    }

    /** What turns out to be outdated until then is asked for all at once. */
    function hold() {
      refreshing = setTimeout(() => {
        refreshing = undefined;
        if (outdated.size) flush();
      }, REFRESH_MS);
    }

    function open() {
      clearTimeout(again);
      source?.close();
      source = new EventSource("/api/v1/events");
      // Nothing is missed from here on, but nobody knows what was missed before.
      source.addEventListener("ready", () => {
        pause = 2_000;
        setConnected(true);
        refresh(EVERYTHING_LIVE);
      });
      source.onmessage = (event) => {
        const news = JSON.parse(event.data) as News;
        // Taken out first, so that the latest news is also the last in line.
        waiting.delete(news.id);
        waiting.set(news.id, news);
        gather ??= setTimeout(() => {
          gather = undefined;
          const all = [...waiting.values()];
          waiting.clear();
          refresh(applyNews(client, all));
        }, GATHER_MS);
      };
      source.onerror = () => {
        setConnected(false);
        // The browser tries again by itself after a break, but not after a refusal.
        if (source?.readyState !== EventSource.CLOSED) return;
        again = setTimeout(open, pause);
        pause = Math.min(pause * 2, 60_000);
      };
    }

    function close() {
      clearTimeout(again);
      source?.close();
      source = undefined;
      setConnected(false);
    }

    // A tab nobody looks at gives its connection back after a while.
    function look() {
      clearTimeout(rest);
      if (document.hidden) rest = setTimeout(close, REST_MS);
      else if (!source) open();
    }

    // The first questions are still being answered.
    hold();
    open();
    document.addEventListener("visibilitychange", look);
    return () => {
      document.removeEventListener("visibilitychange", look);
      clearTimeout(rest);
      clearTimeout(gather);
      clearTimeout(refreshing);
      close();
    };
  }, [client]);

  return <Connected.Provider value={connected}>{children}</Connected.Provider>;
}
