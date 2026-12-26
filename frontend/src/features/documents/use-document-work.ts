"use client";

import { type QueryClient, useMutation, useQueryClient } from "@tanstack/react-query";
import type { Route } from "next";
import { useRouter } from "next/navigation";
import { messageOf } from "@/components/problem-note";
import { tell, warn } from "@/components/toast";
import { api, call } from "@/lib/api/client";
import {
  contentKey,
  documentKey,
  documentListsKey,
  invoicesKey,
  jobsKey,
  nextInvoiceKey,
  statsKey,
} from "@/lib/api/queries";
import type { DocumentDetail } from "@/lib/api/types";

type Again = { scope: "failed" | "all"; discard_reviews: boolean };

/** What can be done with a whole file. */
export function useDocumentWork(document: DocumentDetail) {
  const client = useQueryClient();
  const router = useRouter();
  const { id, filename } = document;
  const path = { document_id: id };

  const again = useMutation({
    mutationFn: (body: Again) =>
      call(api.POST("/v1/documents/{document_id}/reprocess", { params: { path }, body })),
    onSuccess: (started) => {
      client.removeQueries({ queryKey: contentKey(id) });
      client.setQueryData(documentKey(id), started);
    },
    onSettled: () => refresh(client, id),
  });

  const remove = useMutation({
    mutationFn: () => call(api.DELETE("/v1/documents/{document_id}", { params: { path } })),
    onSuccess: () => {
      // Whoever comes back to this address gets to know that the file is gone.
      void client.invalidateQueries({ queryKey: documentKey(id), refetchType: "none" });
      refreshLists(client);
      tell(`Deleted: ${filename}`);
      router.push("/");
    },
  });

  const accept = useMutation({
    mutationFn: (issue: string) =>
      call(
        api.POST("/v1/documents/{document_id}/issues/{issue_id}/dismiss", {
          params: { path: { ...path, issue_id: issue } },
        }),
      ),
    onSuccess: (_, issue) =>
      client.setQueryData<DocumentDetail>(documentKey(id), (known) =>
        known ? { ...known, issues: known.issues.filter((one) => one.id !== issue) } : known,
      ),
    onError: (error) => warn(messageOf(error)),
    onSettled: () => refresh(client, id),
  });

  /** The invoices that an earlier file has as well, all at once. */
  const decideCopies = useMutation({
    mutationFn: (decision: "rejected" | "open") =>
      call(
        api.POST("/v1/documents/{document_id}/copies", { params: { path }, body: { decision } }),
      ),
    onSuccess: (changed) => {
      client.setQueryData(documentKey(id), changed);
      void client.invalidateQueries({ queryKey: invoicesKey });
    },
    onError: (error) => warn(messageOf(error)),
    onSettled: () => refresh(client, id),
  });

  // What leads to another page stays busy until that is shown. A second press would do it twice.
  return {
    again,
    remove: { ...remove, isPending: remove.isPending || remove.isSuccess },
    accept,
    decideCopies,
    typeIn: useTypeIn(id),
  };
}

/** Makes an empty invoice for a page, and opens it. */
export function useTypeIn(documentId: string) {
  const client = useQueryClient();
  const router = useRouter();
  const typeIn = useMutation({
    mutationFn: (page: number) =>
      call(
        api.POST("/v1/documents/{document_id}/records", {
          params: { path: { document_id: documentId } },
          body: { first_page: page },
        }),
      ),
    onSuccess: (invoice) => router.push(`/review/${invoice.id}` as Route),
    onError: (error) => warn(messageOf(error)),
    onSettled: () => refresh(client, documentId),
  });
  return { ...typeIn, isPending: typeIn.isPending || typeIn.isSuccess };
}

function refresh(client: QueryClient, id: string): void {
  void client.invalidateQueries({ queryKey: documentKey(id) });
  refreshLists(client);
}

function refreshLists(client: QueryClient): void {
  for (const queryKey of [documentListsKey, statsKey, nextInvoiceKey, jobsKey]) {
    void client.invalidateQueries({ queryKey });
  }
}
