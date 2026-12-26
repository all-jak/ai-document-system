import {
  infiniteQueryOptions,
  keepPreviousData,
  queryOptions,
  replaceEqualDeep,
} from "@tanstack/react-query";
import { api, call } from "./client";
import type { paths } from "./schema";
import type { DocumentStatus, InvoiceDetail, PageContent, PairStatus, ReviewStatus } from "./types";

/**
 * Every question the app asks the API, with the name it is remembered under. What belongs to a
 * document is stored below the document, so that news about it refreshes all of it.
 */

const LISTED = 50;

export const documentsKey = ["documents"] as const;
export const documentListsKey = [...documentsKey, "list"] as const;
export const documentKey = (id: string) => [...documentsKey, "one", id] as const;
/** What is on the pages. It only changes when a file is read again, whatever people decide. */
export const contentsKey = ["contents"] as const;
export const contentKey = (id: string) => [...contentsKey, id] as const;
export const invoicesKey = ["invoices"] as const;
export const invoiceKey = (id: string) => [...invoicesKey, id] as const;
export const nextInvoiceKey = ["next invoice"] as const;
export const statsKey = ["stats"] as const;
export const jobsKey = ["jobs"] as const;
export const comparisonsKey = ["comparisons"] as const;

export const optionsQuery = queryOptions({
  queryKey: ["options"],
  queryFn: ({ signal }) => call(api.GET("/v1/options", { signal })),
  staleTime: Number.POSITIVE_INFINITY,
});

export const statsQuery = queryOptions({
  queryKey: statsKey,
  queryFn: ({ signal }) => call(api.GET("/v1/stats", { signal })),
});

export type DocumentFilter = { status?: DocumentStatus[]; filename?: string };

export const documentsQuery = (filter: DocumentFilter = {}) =>
  infiniteQueryOptions({
    queryKey: [...documentListsKey, filter],
    queryFn: ({ pageParam, signal }) =>
      call(
        api.GET("/v1/documents", {
          params: { query: { ...filter, before: pageParam, limit: LISTED } },
          signal,
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next,
    placeholderData: keepPreviousData,
  });

export const documentQuery = (id: string) =>
  queryOptions({
    queryKey: documentKey(id),
    queryFn: ({ signal }) =>
      call(
        api.GET("/v1/documents/{document_id}", { params: { path: { document_id: id } }, signal }),
      ),
  });

export const documentInvoicesQuery = (id: string, status: ReviewStatus | null) =>
  infiniteQueryOptions({
    queryKey: [...documentKey(id), "invoices", status],
    queryFn: ({ pageParam, signal }) =>
      call(
        api.GET("/v1/documents/{document_id}/records", {
          params: {
            path: { document_id: id },
            query: { status, limit: 200, offset: pageParam },
          },
          signal,
        }),
      ),
    initialPageParam: 0,
    getNextPageParam: (last, all) =>
      last.more ? all.reduce((sum, page) => sum + page.items.length, 0) : null,
    placeholderData: keepPreviousData,
  });

/** The first few invoices of a document that wait for somebody, or that are on some pages. */
export const fewInvoicesQuery = (
  id: string,
  which: { page_from: number; page_to: number } | { status: ReviewStatus },
  limit: number,
) =>
  queryOptions({
    queryKey: [...documentKey(id), "few invoices", which, limit],
    queryFn: ({ signal }) =>
      call(
        api.GET("/v1/documents/{document_id}/records", {
          params: { path: { document_id: id }, query: { ...which, limit } },
          signal,
        }),
      ),
  });

export const documentHistoryQuery = (id: string) =>
  queryOptions({
    queryKey: [...documentKey(id), "history"],
    queryFn: ({ signal }) =>
      call(
        api.GET("/v1/documents/{document_id}/events", {
          params: { path: { document_id: id } },
          signal,
        }),
      ),
  });

export const pagesQuery = (id: string) =>
  queryOptions({
    queryKey: [...documentKey(id), "pages"],
    queryFn: ({ signal }) =>
      call(
        api.GET("/v1/documents/{document_id}/pages", {
          params: { path: { document_id: id } },
          signal,
        }),
      ),
  });

export const pageQuery = (id: string, number: number) =>
  queryOptions({
    queryKey: [...contentKey(id), number],
    queryFn: ({ signal }) =>
      // The client's own types lose track of how long the lists of numbers are.
      call(
        api.GET("/v1/documents/{document_id}/pages/{number}", {
          params: { path: { document_id: id, number } },
          signal,
        }),
      ) as Promise<PageContent>,
    staleTime: 5 * 60_000,
  });

export const fileAddress = (id: string) => `/api/v1/documents/${id}/file`;

export function pageImage(id: string, number: number, width: number): string {
  return `/api/v1/documents/${id}/pages/${number}/image?width=${width}`;
}

export const invoiceQuery = (id: string) =>
  queryOptions({
    queryKey: invoiceKey(id),
    queryFn: ({ signal }) =>
      call(
        api.GET("/v1/records/{record_id}", { params: { path: { record_id: id } }, signal }),
      ) as Promise<InvoiceDetail>,
    structuralSharing: (before, after) => {
      const [known, now] = [before, after] as [InvoiceDetail | undefined, InvoiceDetail];
      // Asked for before something was saved, and answered after that.
      return known && known.version > now.version ? known : replaceEqualDeep(known, now);
    },
  });

export const invoiceHistoryQuery = (id: string) =>
  queryOptions({
    queryKey: [...invoiceKey(id), "history"],
    queryFn: ({ signal }) =>
      call(
        api.GET("/v1/records/{record_id}/history", {
          params: { path: { record_id: id } },
          signal,
        }),
      ),
  });

export const nextInvoiceQuery = (after: string | null) =>
  queryOptions({
    queryKey: [...nextInvoiceKey, after],
    queryFn: ({ signal }) =>
      call(api.GET("/v1/review/next", { params: { query: { after } }, signal })),
    staleTime: 0,
  });

const FOUND = 25;

export type InvoiceFilters = NonNullable<
  paths["/v1/records/export.csv"]["get"]["parameters"]["query"]
>;

/** Without words these are the invoices that pass the filters. Asked for anew on every visit. */
export const searchQuery = (words: string, filters: InvoiceFilters) =>
  infiniteQueryOptions({
    queryKey: ["search", words, filters],
    queryFn: ({ pageParam, signal }) =>
      call(
        api.GET("/v1/search", {
          params: {
            query: { ...filters, q: words || undefined, limit: FOUND, offset: pageParam },
          },
          signal,
        }),
      ),
    initialPageParam: 0,
    getNextPageParam: (last, all) =>
      last.more ? all.reduce((sum, page) => sum + page.hits.length, 0) : null,
    placeholderData: keepPreviousData,
    staleTime: 0,
  });

/** Where the invoices that pass the filters can be downloaded as a table. */
export function exportAddress(filters: InvoiceFilters): string {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(filters)) if (value) query.set(name, String(value));
  return `/api/v1/records/export.csv${query.size ? `?${query}` : ""}`;
}

export const jobsQuery = (status: "failed" | "running" | "queued") =>
  infiniteQueryOptions({
    queryKey: [...jobsKey, status],
    queryFn: ({ pageParam, signal }) =>
      call(
        api.GET("/v1/jobs", {
          params: { query: { status, cursor: pageParam, limit: LISTED } },
          signal,
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next,
  });

export const comparisonsQuery = infiniteQueryOptions({
  queryKey: [...comparisonsKey, "list"],
  queryFn: ({ pageParam, signal }) =>
    call(
      api.GET("/v1/comparisons", {
        params: { query: { limit: LISTED, offset: pageParam } },
        signal,
      }),
    ),
  initialPageParam: 0,
  getNextPageParam: (last, all) =>
    last.more ? all.reduce((sum, page) => sum + page.items.length, 0) : null,
});

export const comparisonQuery = (id: string) =>
  queryOptions({
    queryKey: [...comparisonsKey, "one", id],
    queryFn: ({ signal }) =>
      call(
        api.GET("/v1/comparisons/{comparison_id}", {
          params: { path: { comparison_id: id } },
          signal,
        }),
      ),
  });

export const pairsQuery = (id: string, status: PairStatus | null) =>
  infiniteQueryOptions({
    queryKey: [...comparisonsKey, "one", id, "pairs", status],
    queryFn: ({ pageParam, signal }) =>
      call(
        api.GET("/v1/comparisons/{comparison_id}/pairs", {
          params: {
            path: { comparison_id: id },
            query: { status, limit: 100, offset: pageParam },
          },
          signal,
        }),
      ),
    initialPageParam: 0,
    getNextPageParam: (last, all) =>
      last.more ? all.reduce((sum, page) => sum + page.pairs.length, 0) : null,
    placeholderData: keepPreviousData,
  });

/** One pair of a report, and its neighbours among those with this status. A report never changes. */
export const pairQuery = (id: string, position: number, status: PairStatus | null) =>
  queryOptions({
    queryKey: [...comparisonsKey, "one", id, "pair", position, status],
    queryFn: ({ signal }) =>
      call(
        api.GET("/v1/comparisons/{comparison_id}/pairs/{position}", {
          params: { path: { comparison_id: id, position }, query: { status } },
          signal,
        }),
      ),
    staleTime: Number.POSITIVE_INFINITY,
  });
