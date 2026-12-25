import type { InfiniteData, QueryClient, QueryKey } from "@tanstack/react-query";
import {
  contentKey,
  contentsKey,
  documentKey,
  documentListsKey,
  documentsKey,
  jobsKey,
  nextInvoiceKey,
  statsKey,
} from "@/lib/api/queries";
import type { Document, DocumentDetail } from "@/lib/api/types";
import { isUnfinished, mergeProgress, type News } from "./progress";

type List = InfiniteData<{ items: Document[]; next: string | null }>;

/**
 * Puts news into what is on screen. Returns what has to be asked for again, because the news
 * alone doesn't tell.
 */
export function applyNews(client: QueryClient, all: readonly News[]): QueryKey[] {
  const byId = new Map(all.map((news) => [news.id, news]));
  const listed = new Set<string>();
  client.setQueriesData<List>({ queryKey: documentListsKey }, (list) => {
    if (!list) return list;
    return {
      ...list,
      pages: list.pages.map((page) => ({
        ...page,
        items: page.items.flatMap((document) => {
          const news = byId.get(document.id);
          if (!news) return [document];
          listed.add(document.id);
          return news.status === "deleted" ? [] : [mergeProgress(document, news)];
        }),
      })),
    };
  });

  /** Finished or deleted. Whoever has a deleted one open is told by the answer that it is gone. */
  const over: QueryKey[] = [];
  for (const news of byId.values()) {
    if (news.status !== "deleted") {
      client.setQueryData<DocumentDetail>(documentKey(news.id), (document) =>
        document ? mergeProgress(document, news) : document,
      );
      if (isUnfinished(news.status)) continue;
    }
    over.push(documentKey(news.id), contentKey(news.id));
  }

  const settled = over.length > 0;
  const unknown = all.some((news) => !listed.has(news.id));
  const started = all.some((news) => news.status === "queued");
  return [
    ...over,
    ...(settled || unknown ? [documentListsKey] : []),
    ...(settled || unknown || started ? [statsKey] : []),
    ...(settled || started ? [jobsKey] : []),
    ...(settled ? [nextInvoiceKey] : []),
  ];
}

/** Whatever news can be about. */
export const EVERYTHING_LIVE: readonly QueryKey[] = [
  documentsKey,
  contentsKey,
  statsKey,
  nextInvoiceKey,
  jobsKey,
];
