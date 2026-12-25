import { type InfiniteData, QueryClient } from "@tanstack/react-query";
import { beforeEach, describe, expect, it } from "vitest";
import {
  documentKey,
  documentListsKey,
  documentsQuery,
  jobsKey,
  nextInvoiceKey,
  statsKey,
} from "@/lib/api/queries";
import type { Document } from "@/lib/api/types";
import { aDocument } from "../../../tests/samples";
import { applyNews } from "./apply";
import type { News } from "./progress";

type List = InfiniteData<{ items: Document[]; next: string | null }>;

const reading = aDocument({ id: "a", status: "processing", page_count: 9, pages_done: 1 });
const other = aDocument({ id: "b" });
const listKey = documentsQuery().queryKey;

let client: QueryClient;

beforeEach(() => {
  client = new QueryClient();
  const list: List = { pages: [{ items: [reading, other], next: null }], pageParams: [null] };
  client.setQueryData(listKey, list as never);
  client.setQueryData(documentKey("a"), { ...reading, issues: [] });
});

function listed(): Document[] {
  return (client.getQueryData(listKey) as unknown as List).pages.flatMap((page) => page.items);
}

function news(change: Partial<Document>): News {
  return { ...reading, ...change };
}

describe("news about documents", () => {
  it("moves the lists and the open document on without asking the server", () => {
    const refresh = applyNews(client, [news({ pages_done: 5 })]);
    expect(refresh).toEqual([]);
    expect(listed()[0]?.pages_done).toBe(5);
    expect(listed()[1]).toBe(other);
    expect(client.getQueryData(documentKey("a"))).toMatchObject({ pages_done: 5, issues: [] });
  });

  it("asks again once a document is finished, because its invoices are there now", () => {
    const refresh = applyNews(client, [news({ status: "needs_review" })]);
    expect(listed()[0]?.status).toBe("needs_review");
    expect(refresh).toEqual(
      expect.arrayContaining([documentKey("a"), documentListsKey, statsKey, nextInvoiceKey]),
    );
  });

  it("asks for the list again when a document is new to it", () => {
    expect(applyNews(client, [news({ id: "new" })])).toEqual([documentListsKey, statsKey]);
  });

  it("counts again when a document starts over, also one that is listed", () => {
    expect(applyNews(client, [news({ id: "b", status: "queued", run: 2 })])).toEqual([
      statsKey,
      jobsKey,
    ]);
    expect(listed()[1]?.status).toBe("queued");
  });

  it("takes a deleted document off the list", () => {
    const refresh = applyNews(client, [{ id: "a", status: "deleted" }]);
    expect(listed().map((document) => document.id)).toEqual(["b"]);
    expect(refresh).toContain(statsKey);
  });

  it("asks for a deleted document again, so that whoever has it open is told", () => {
    expect(applyNews(client, [{ id: "a", status: "deleted" }])).toContainEqual(documentKey("a"));
  });
});
