"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Blank, Loading } from "@/components/blank";
import { buttonClass } from "@/components/button";
import { ProblemNote } from "@/components/problem-note";
import { Tab, TabList, TabPanel, Tabs } from "@/components/tabs";
import { usePolling } from "@/features/live/live";
import { isUnfinished } from "@/features/live/progress";
import { isProblem } from "@/lib/api/client";
import { documentQuery } from "@/lib/api/queries";
import type { DocumentDetail } from "@/lib/api/types";
import { INSIDE, isWorkbook } from "@/lib/kind";
import { useQueryState } from "@/lib/use-query-state";
import { DocumentHead } from "./document-head";
import { HistoryTab } from "./history-tab";
import { InvoicesTab } from "./invoices-tab";
import { PagesTab, type SentTo } from "./pages-tab";
import { Problems } from "./problems";

type View = "invoices" | "pages" | "history";

/** A file: what was found in it, its pages, and what happened to it. */
export function DocumentScreen({ id }: { id: string }) {
  const poll = usePolling(true);
  const document = useQuery({
    ...documentQuery(id),
    refetchInterval: ({ state }) => (state.data && isUnfinished(state.data.status) ? poll : false),
  });
  const gone = isProblem(document.error) && document.error.status === 404;

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5 px-4 py-6 sm:px-8">
      {document.data && !gone ? (
        <File document={document.data} />
      ) : document.isError ? (
        <div className="flex flex-col items-start gap-4">
          <ProblemNote
            error={document.error}
            onRetry={gone ? undefined : () => void document.refetch()}
            className="w-full"
          />
          <Link href="/" className={buttonClass()}>
            Go to the inbox
          </Link>
        </div>
      ) : (
        <>
          <Loading what="the file" />
          <Blank className="h-8 w-72 max-w-full" />
          <Blank className="h-5 w-96 max-w-full" />
          <Blank className="mt-10 h-72 bg-wash" />
        </>
      )}
    </div>
  );
}

function File({ document: file }: { document: DocumentDetail }) {
  const [params, setParams] = useQueryState();
  const view = viewIn(params);
  const [sentTo, setSentTo] = useState<SentTo | null>(null);

  useEffect(() => {
    document.title = `${file.filename} · AI Doc System`;
  }, [file.filename]);

  function show(next: View, page?: number) {
    setSentTo(page ? { page } : null);
    setParams({ view: next === "invoices" ? null : next, page: null, status: null }, "replace");
  }

  return (
    <>
      <DocumentHead document={file} />
      <Problems document={file} onPages={(first) => show("pages", first)} />
      <Tabs value={view} onValueChange={(next) => show(next as View)}>
        <TabList label="About this file">
          <Tab value="invoices" count={file.records}>
            Invoices
          </Tab>
          <Tab
            value="pages"
            count={isWorkbook(file.kind) ? undefined : (file.page_count ?? undefined)}
          >
            {INSIDE[file.kind]}
          </Tab>
          <Tab value="history">History</Tab>
        </TabList>
        <TabPanel value="invoices" className="pt-4">
          <InvoicesTab document={file} />
        </TabPanel>
        <TabPanel value="pages" className="pt-4">
          <PagesTab document={file} sentTo={sentTo} />
        </TabPanel>
        <TabPanel value="history" className="pt-4">
          <HistoryTab document={file} />
        </TabPanel>
      </Tabs>
    </>
  );
}

/** An address that names a page is about the pages. */
function viewIn(params: URLSearchParams): View {
  const view = params.get("view");
  if (view === "pages" || view === "history") return view;
  return params.has("page") && view === null ? "pages" : "invoices";
}
