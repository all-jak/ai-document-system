"use client";

import { type QueryClient, useMutation, useQueryClient } from "@tanstack/react-query";
import type { Route } from "next";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { messageOf } from "@/components/problem-note";
import { tell, warn } from "@/components/toast";
import { api, call, isProblem } from "@/lib/api/client";
import {
  documentKey,
  documentListsKey,
  invoiceKey,
  invoiceQuery,
  nextInvoiceKey,
  nextInvoiceQuery,
  statsKey,
} from "@/lib/api/queries";
import type { Corrections, Decision, InvoiceDetail } from "@/lib/api/types";
import type { Draft } from "./draft";
import { sending } from "./use-draft";

export type Deed = {
  save?: { changes: Corrections; draft: Draft; rows: readonly string[] };
  decision?: Decision;
};

/** Saving, deciding, and moving on to the next invoice. */
export function useReview(
  invoice: InvoiceDetail,
  { onHeld }: { onHeld: (invoice: InvoiceDetail) => void },
) {
  const client = useQueryClient();
  const router = useRouter();
  /** The version that was decided on here, after which the next invoice is on its way. */
  const [left, setLeft] = useState<number | null>(null);

  async function moveOn() {
    const next = await client.fetchQuery(nextInvoiceQuery(invoice.id)).catch(() => null);
    router.push((next?.record_id ? `/review/${next.record_id}` : "/review") as Route);
  }

  async function takeBack(decided: InvoiceDetail) {
    try {
      keep(client, await decide(decided, "open"));
      router.push(`/review/${decided.id}` as Route);
    } catch (error) {
      warn(messageOf(error));
    } finally {
      refresh(client, decided);
    }
  }

  const act = useMutation({
    mutationFn: async ({ save, decision }: Deed) => {
      let current = invoice;
      if (save) {
        current = await sending({ invoice, ...save }, () => correct(invoice, save.changes));
        keep(client, current);
      }
      // What was just typed may not add up either, and then somebody should see that first.
      const held = Boolean(save) && decision === "approved" && hasErrors(current);
      if (decision && !held) {
        current = await decide(current, decision);
        keep(client, current);
      }
      return { current, held };
    },
    onSuccess: ({ current, held }, { decision }) => {
      if (held) tell("Saved, but not approved: something still doesn’t add up.");
      else if (decision === "approved" || decision === "rejected") {
        const deed = decision === "approved" ? "Approved" : "Set aside";
        tell(`${deed}: ${nameOf(current)}`, {
          label: "Undo",
          onClick: () => void takeBack(current),
        });
      } else if (!decision) {
        tell(current.review_status === "passed" ? "Saved. All checks are passed now." : "Saved");
      }
    },
    onSettled: (_, error) => {
      refresh(client, invoice);
      // Its file was deleted or read again: the page itself has to say so.
      if (isProblem(error) && error.status === 404) {
        void client.invalidateQueries({ queryKey: invoiceKey(invoice.id), exact: true });
      }
    },
  });

  /** Fetches the invoice as it is now. What was typed stays. */
  const load = useMutation({
    mutationFn: () => client.fetchQuery({ ...invoiceQuery(invoice.id), staleTime: 0 }),
  });
  // Until the form shows what they have made of it, it isn't settled that somebody was faster.
  const isLoaded = load.data !== undefined && load.data.version <= invoice.version;

  const deed = act.isPending || left === invoice.version ? act.variables : undefined;
  const isLeaving = deed?.decision === "approved" || deed?.decision === "rejected";

  return {
    act: (deed: Deed) => {
      load.reset();
      act.mutate(deed, {
        // Only for somebody who is still here. Whoever has left the page stays where they are.
        onSuccess: ({ current, held }) => {
          if (held) onHeld(current);
          else if (deed.decision && deed.decision !== "open") {
            setLeft(current.version);
            void moveOn();
          }
        },
      });
    },
    /** Somebody else has changed the invoice, so that nothing can be saved before that is seen. */
    outdated:
      isProblem(act.error) && act.error.code === "changed_meanwhile" && !isLoaded
        ? { load: () => load.mutate(), isLoading: load.isPending || load.isSuccess }
        : null,
    forget: () => {
      load.reset();
      act.reset();
    },
    busy: deed ?? null,
    /** The invoice is decided on or is about to be, and the next one takes its place. */
    isLeaving,
    error: load.error ?? (isLoaded ? null : act.error),
    /** What the server has refused, by the names of what was sent. */
    refused: { fields: isProblem(act.error) ? act.error.fields : {}, rows: rowsOf(act.variables) },
  };
}

function rowsOf(deed: Deed | undefined): readonly string[] {
  return deed?.save?.rows ?? [];
}

export function hasErrors(invoice: InvoiceDetail): boolean {
  return invoice.issues.some((issue) => issue.severity === "error");
}

export function nameOf(invoice: InvoiceDetail): string {
  return invoice.invoice_number ?? "an invoice without a number";
}

function correct(invoice: InvoiceDetail, body: Corrections): Promise<InvoiceDetail> {
  const params = onlyThisVersion(invoice);
  return call(
    api.PATCH("/v1/records/{record_id}", { params, body }),
  ) as unknown as Promise<InvoiceDetail>;
}

function decide(invoice: InvoiceDetail, decision: Decision): Promise<InvoiceDetail> {
  const params = onlyThisVersion(invoice);
  return call(
    api.POST("/v1/records/{record_id}/decision", { params, body: { decision } }),
  ) as unknown as Promise<InvoiceDetail>;
}

function onlyThisVersion({ id, version }: InvoiceDetail) {
  return { path: { record_id: id }, header: { "if-match": `"${version}"` } };
}

function keep(client: QueryClient, invoice: InvoiceDetail): void {
  client.setQueryData(invoiceKey(invoice.id), invoice);
}

/** Everything else that shows something about this invoice. */
function refresh(client: QueryClient, invoice: InvoiceDetail): void {
  for (const queryKey of [
    [...invoiceKey(invoice.id), "history"],
    documentKey(invoice.document_id),
    documentListsKey,
    nextInvoiceKey,
    statsKey,
  ]) {
    void client.invalidateQueries({ queryKey });
  }
}
