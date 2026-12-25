import { isProblem } from "@/lib/api/client";
import type { UploadResult } from "@/lib/api/types";
import { count } from "@/lib/format";

export type UploadState = "waiting" | "sending" | "done" | "duplicate" | "rejected" | "failed";

export type UploadItem = {
  readonly key: string;
  readonly name: string;
  readonly size: number;
  readonly state: UploadState;
  /** From 0 to 1. */
  readonly progress: number;
  readonly message: string | null;
  readonly documentId: string | null;
};

/** Neither there yet nor refused. */
export function isOnItsWay({ state }: UploadItem): boolean {
  return state === "waiting" || state === "sending";
}

export type Limits = { extensions: readonly string[]; megabytes: number };

type Result = Pick<UploadResult, "status" | "document_id" | "error">;

/** Sends some files in one request and answers with one result for each. */
export type Send = (
  files: File[],
  options: { force: boolean; onProgress: (sentBytes: number) => void },
) => Promise<Result[]>;

const LEFTOVERS = /^(\.|~\$|thumbs\.db$|desktop\.ini$)/i;
const SLOWER_MS = 10_000;

/**
 * Files on their way to the server. Small ones share a request, so that a folder of a thousand
 * invoices is some fifty requests, and big ones travel alone.
 */
export class UploadQueue {
  #items: readonly UploadItem[] = [];
  #files = new Map<string, { file: File; force: boolean }>();
  #listeners = new Set<() => void>();
  #send: Send;
  #limits: { perRequest: number; bytesPerRequest: number; atOnce: number };
  #requests = 0;
  #added = 0;
  #paused = false;

  constructor(send: Send, limits = { perRequest: 20, bytesPerRequest: 8_000_000, atOnce: 3 }) {
    this.#send = send;
    this.#limits = limits;
  }

  get items(): readonly UploadItem[] {
    return this.#items;
  }

  subscribe(listener: () => void): () => void {
    this.#listeners.add(listener);
    return () => this.#listeners.delete(listener);
  }

  add(files: Iterable<File>, limits: Limits): void {
    const added: UploadItem[] = [];
    for (const file of files) {
      if (LEFTOVERS.test(file.name)) continue;
      this.#added += 1;
      const key = `${this.#added}`;
      const refusal = refuse(file, limits);
      this.#files.set(key, { file, force: false });
      added.push({
        key,
        name: file.name,
        size: file.size,
        state: refusal ? "rejected" : "waiting",
        progress: 0,
        message: refusal,
        documentId: null,
      });
    }
    this.#set([...this.#items, ...added]);
    this.#next();
  }

  sendAgain(key: string, { force = false } = {}): void {
    const entry = this.#files.get(key);
    if (!entry) return;
    this.#files.set(key, { ...entry, force });
    this.#change([key], { state: "waiting", progress: 0, message: null });
    this.#next();
  }

  /** Goes on with what is waiting, after a pause. */
  resume(): void {
    this.#paused = false;
    this.#next();
  }

  /** Takes everything off the list that needs nothing more. */
  clear(): void {
    const kept = this.#items.filter(isOnItsWay);
    const keys = new Set(kept.map((item) => item.key));
    for (const key of this.#files.keys()) if (!keys.has(key)) this.#files.delete(key);
    this.#set(kept);
  }

  #next(): void {
    while (!this.#paused && this.#requests < this.#limits.atOnce) {
      const batch = this.#batch();
      if (!batch.length) return;
      void this.#transfer(batch);
    }
  }

  #batch(): UploadItem[] {
    const batch: UploadItem[] = [];
    let bytes = 0;
    let force: boolean | undefined;
    for (const item of this.#items) {
      if (item.state !== "waiting") continue;
      const wanted = this.#files.get(item.key)?.force ?? false;
      const full = batch.length >= this.#limits.perRequest;
      const tooBig = bytes + item.size > this.#limits.bytesPerRequest;
      if (batch.length && (full || tooBig || wanted !== force)) break;
      batch.push(item);
      bytes += item.size;
      force = wanted;
    }
    return batch;
  }

  async #transfer(batch: UploadItem[]): Promise<void> {
    const keys = batch.map((item) => item.key);
    const entries = keys.flatMap((key) => this.#files.get(key) ?? []);
    this.#requests += 1;
    this.#change(keys, { state: "sending" });
    try {
      const results = await this.#send(
        entries.map((entry) => entry.file),
        {
          force: entries[0]?.force ?? false,
          onProgress: (sent) => this.#progress(batch, sent),
        },
      );
      const byKey = new Map(keys.map((key, index) => [key, results[index]]));
      this.#set(
        this.#items.map((item) =>
          byKey.has(item.key) ? { ...item, ...outcome(byKey.get(item.key)) } : item,
        ),
      );
    } catch (error) {
      if (isProblem(error) && error.status === 429) this.#pause(keys, SLOWER_MS);
      // Nobody is signed in any more, which says nothing about the files.
      else if (isProblem(error) && error.status === 401) this.#pause(keys);
      else {
        const message = isProblem(error) ? error.message : "The upload stopped. Try again.";
        this.#change(keys, { state: "failed", progress: 0, message });
      }
    } finally {
      this.#requests -= 1;
      this.#next();
    }
  }

  #progress(batch: UploadItem[], sent: number): void {
    let before = 0;
    const progress = new Map<string, number>();
    for (const item of batch) {
      progress.set(item.key, Math.min(1, Math.max(0, (sent - before) / item.size)));
      before += item.size;
    }
    this.#set(
      this.#items.map((item) =>
        item.state === "sending" && progress.has(item.key)
          ? { ...item, progress: progress.get(item.key) ?? 0 }
          : item,
      ),
    );
  }

  #pause(keys: string[], milliseconds?: number): void {
    this.#change(keys, { state: "waiting", progress: 0 });
    if (this.#paused) return;
    this.#paused = true;
    if (milliseconds) setTimeout(() => this.resume(), milliseconds);
  }

  #change(keys: string[], change: Partial<UploadItem>): void {
    const wanted = new Set(keys);
    this.#set(this.#items.map((item) => (wanted.has(item.key) ? { ...item, ...change } : item)));
  }

  #set(items: readonly UploadItem[]): void {
    this.#items = items;
    for (const listener of this.#listeners) listener();
  }
}

function outcome(result: Result | undefined): Partial<UploadItem> {
  if (!result) {
    return { state: "failed", progress: 0, message: "The server gave no answer for this file." };
  }
  const documentId = result.document_id ?? null;
  if (result.status === "accepted") {
    return { state: "done", progress: 1, message: null, documentId };
  }
  if (result.status === "duplicate") {
    return { state: "duplicate", progress: 1, message: "This file is already here.", documentId };
  }
  const message = result.error?.message ?? "This file can't be read.";
  return { state: "rejected", progress: 0, message };
}

function refuse(file: File, limits: Limits): string | null {
  const extension = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
  if (!limits.extensions.includes(extension)) {
    return `This kind of file can't be read. Use ${kinds(limits.extensions)}.`;
  }
  if (file.size === 0) return "This file is empty.";
  if (file.size > limits.megabytes * 1_000_000) {
    return `This file is larger than ${limits.megabytes} MB.`;
  }
  return null;
}

const SAME_KIND: Record<string, string> = { jpeg: "jpg", tif: "tiff" };

/** ".pdf", ".jpg", ".jpeg" and ".csv" are "PDF, JPG or CSV". */
export function kinds(extensions: readonly string[], joiner = "or"): string {
  const names = extensions.map((extension) => extension.replace(".", ""));
  const unique = [...new Set(names.map((name) => (SAME_KIND[name] ?? name).toUpperCase()))];
  const last = unique.pop() ?? "";
  return unique.length ? `${unique.join(", ")} ${joiner} ${last}` : last;
}

/** "3 of 12 files uploaded", for a list that is still moving. */
export function summary(items: readonly UploadItem[]): string {
  const arrived = items.filter(({ state }) => state === "done" || state === "duplicate").length;
  return `${arrived} of ${count(items.length, "file")} uploaded`;
}
