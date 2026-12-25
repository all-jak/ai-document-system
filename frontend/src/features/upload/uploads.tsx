"use client";

import { type QueryClient, useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  type ReactNode,
  useContext,
  useEffect,
  useState,
  useSyncExternalStore,
} from "react";
import { warn } from "@/components/toast";
import { noticeIfRefused, renewed } from "@/features/session/ended";
import { documentListsKey, optionsQuery, statsKey } from "@/lib/api/queries";
import { isOnItsWay, type Send, UploadQueue } from "./queue";
import { sendFiles } from "./send";

const Uploads = createContext<UploadQueue | null>(null);

/** Holds the uploads above the pages, so that they go on when someone moves around. */
export function UploadProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const [queue] = useState(() => new UploadQueue(sendAndList(client)));
  useEffect(() => renewed.hear(() => queue.resume()), [queue]);
  useEffect(() => {
    function stay(event: BeforeUnloadEvent) {
      if (queue.items.some(isOnItsWay)) event.preventDefault();
    }
    window.addEventListener("beforeunload", stay);
    return () => window.removeEventListener("beforeunload", stay);
  }, [queue]);
  return <Uploads.Provider value={queue}>{children}</Uploads.Provider>;
}

/** What has arrived belongs on the list at once, without waiting for the server to say so. */
function sendAndList(client: QueryClient): Send {
  return async (files, options) => {
    const results = await sendFiles(files, options).catch((error) => {
      noticeIfRefused(error);
      throw error;
    });
    for (const queryKey of [documentListsKey, statsKey]) {
      void client.invalidateQueries({ queryKey });
    }
    return results;
  };
}

function useQueue(): UploadQueue {
  const queue = useContext(Uploads);
  if (!queue) throw new Error("This needs an UploadProvider around it.");
  return queue;
}

export function useUploads() {
  const queue = useQueue();
  const client = useQueryClient();
  const items = useSyncExternalStore(
    (listener) => queue.subscribe(listener),
    () => queue.items,
    () => queue.items,
  );

  async function add(files: Iterable<File>) {
    const chosen = [...files];
    try {
      const { extensions, max_upload_mb: megabytes } = await client.ensureQueryData(optionsQuery);
      queue.add(chosen, { extensions, megabytes });
    } catch {
      warn("The upload can't start: there is no connection to the server.");
    }
  }

  return { queue, items, add };
}
