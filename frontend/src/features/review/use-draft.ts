"use client";

import { useSyncExternalStore } from "react";
import type { InvoiceDetail } from "@/lib/api/types";
import { type Draft, type Edit, EMPTY, edit, isChanged } from "./draft";
import { afterSaving, carriedOver } from "./merge";

/** Changes that aren't saved yet, and the version of the invoice that they were made on. */
type Kept = {
  readonly invoice: InvoiceDetail;
  readonly draft: Draft;
  /** They are on their way. What comes in meanwhile may already be what comes of them. */
  readonly sending: boolean;
};

/** Outside the pages, so that a look at another invoice in between loses nothing. */
const kept = new Map<string, Kept>();
const listeners = new Set<() => void>();
const NONE: readonly InvoiceDetail[] = [];
let unsaved = NONE;
let author: string | null = null;

/** An invoice as it was last heard of, and what somebody has changed on it and not saved yet. */
export function useDraft(fetched: InvoiceDetail) {
  const { id } = fetched;
  const own = useSyncExternalStore(
    subscribe,
    () => kept.get(id),
    () => undefined,
  );
  const { invoice, draft } = newest(own, fetched);
  return {
    invoice,
    draft,
    change: (step: Edit) => {
      // Not what was on screen: a click can bring two changes, one for leaving the box before it.
      const now = newest(kept.get(id), fetched);
      const next = edit(now.invoice, now.draft, step);
      if (next !== now.draft) put({ ...now, draft: next });
    },
  };
}

function newest(own: Kept | undefined, fetched: InvoiceDetail): Kept {
  if (!own) return { invoice: fetched, draft: EMPTY, sending: false };
  if (own.sending || own.invoice.version > fetched.version) return own;
  const isSame = own.invoice.version === fetched.version;
  const draft = isSame ? own.draft : carriedOver(own.draft, own.invoice, fetched);
  return { ...own, invoice: fetched, draft };
}

/** Saves what was changed. What is typed in the meantime is still to be saved after that. */
export async function sending(
  sent: { invoice: InvoiceDetail; draft: Draft; rows: readonly string[] },
  send: () => Promise<InvoiceDetail>,
): Promise<InvoiceDetail> {
  const { invoice: before, draft, rows } = sent;
  put({ invoice: before, draft, sending: true });
  try {
    const after = await send();
    const now = kept.get(before.id);
    if (now) {
      const left = afterSaving(now.draft, { draft, rows, before, after });
      put({ invoice: after, draft: left, sending: false });
    }
    return after;
  } catch (error) {
    const now = kept.get(before.id);
    if (now) put({ ...now, sending: false });
    throw error;
  }
}

/** Every invoice with changes that aren't saved. The one that was changed last comes last. */
export function useUnsaved(): readonly InvoiceDetail[] {
  return useSyncExternalStore(
    subscribe,
    () => unsaved,
    () => NONE,
  );
}

/** Drops what was typed, for an invoice that is no longer there. */
export function forget(id: string): void {
  if (kept.delete(id)) tell();
}

export function forgetAll(): void {
  kept.clear();
  tell();
}

/** Says who is typing from now on. Nobody can save what somebody else has left here. */
export function writtenBy(person: string | null): void {
  if (person !== author) forgetAll();
  author = person;
}

function put(next: Kept): void {
  // One with nothing left to save was only there until the page itself had heard of the version.
  for (const [id, { draft }] of kept) if (!isChanged(draft)) kept.delete(id);
  kept.delete(next.invoice.id);
  kept.set(next.invoice.id, next);
  tell();
}

function tell(): void {
  const now = [...kept.values()].filter(({ draft }) => isChanged(draft));
  const isSame = now.length === unsaved.length && now.every((one, i) => one.invoice === unsaved[i]);
  if (!isSame) unsaved = now.map(({ invoice }) => invoice);
  // Only while there is something to lose: browsers keep pages without it ready for "Back".
  if (unsaved.length) window.addEventListener("beforeunload", ask);
  else window.removeEventListener("beforeunload", ask);
  for (const listener of listeners) listener();
}

function ask(event: BeforeUnloadEvent): void {
  event.preventDefault();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
