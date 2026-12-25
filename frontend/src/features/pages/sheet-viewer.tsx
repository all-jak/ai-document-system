"use client";

import { useQuery } from "@tanstack/react-query";
import { useRef } from "react";
import { Blank, Loading } from "@/components/blank";
import { ProblemNote } from "@/components/problem-note";
import { pagesQuery } from "@/lib/api/queries";
import { count } from "@/lib/format";
import { useWidth } from "@/lib/use-size";
import { useAhead } from "./ahead";
import { Frame } from "./frame";
import { sheetsOf } from "./sheet";
import { SheetGrid } from "./sheet-grid";
import type { ViewerProps } from "./viewer";

/** How soon to look again for the sheets of a workbook that wasn't read yet. */
const NOT_YET_MS = 3_000;

/** A page is a block of rows here. Whichever one is asked for, its whole sheet is shown. */
export function SheetViewer({
  documentId,
  page,
  onPage,
  marks = [],
  active = null,
  onActive,
  filling,
  onPick,
  beside,
  ahead,
}: ViewerProps) {
  const scroller = useRef<HTMLDivElement>(null);
  const width = useWidth(scroller);
  const pages = useQuery({
    ...pagesQuery(documentId),
    refetchInterval: ({ state }) => (state.data?.length ? false : NOT_YET_MS),
  });
  useAhead(ahead, width);

  const sheets = sheetsOf(pages.data ?? []);
  const holds = (one: number) =>
    sheets.findIndex(({ blocks }) => blocks.some((b) => b.page === one));
  const index = Math.max(0, holds(page));
  const sheet = sheets[index];

  return (
    <Frame
      word="sheet"
      at={index + 1}
      of={sheets.length}
      onGo={(to) => {
        const first = sheets[to - 1]?.blocks[0];
        if (first) onPage(first.page);
      }}
      beside={beside}
      title={
        sheet && (
          <>
            {sheet.name && <span className="mr-3 font-medium text-print">{sheet.name}</span>}
            <span className="figures">{count(sheet.rows, "row")}</span>
          </>
        )
      }
      scroller={scroller}
    >
      {sheet ? (
        <SheetGrid
          key={`${documentId} ${index}`}
          documentId={documentId}
          sheet={sheet}
          page={page}
          marks={marks.filter((mark) => holds(mark.page) === index)}
          active={active}
          onActive={onActive}
          filling={filling}
          onPick={onPick}
          scroller={scroller}
        />
      ) : pages.isError ? (
        <div className="p-5">
          <ProblemNote error={pages.error} onRetry={() => void pages.refetch()} />
        </div>
      ) : (
        <div className="p-5">
          <Loading what="sheet" />
          <Blank className="h-72 bg-wash" />
        </div>
      )}
    </Frame>
  );
}
