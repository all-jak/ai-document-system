"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Minimize2, ZoomIn, ZoomOut } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Blank, Loading } from "@/components/blank";
import { Button } from "@/components/button";
import { Hint } from "@/components/hint";
import { Notice } from "@/components/notice";
import { ProblemNote } from "@/components/problem-note";
import { isProblem } from "@/lib/api/client";
import { pageQuery } from "@/lib/api/queries";
import { useWidth } from "@/lib/use-size";
import { aboutPage } from "./about-pages";
import { useAhead } from "./ahead";
import { Frame } from "./frame";
import { fittingWidth, MARGIN, PrintedPage } from "./printed-page";
import type { ViewerProps } from "./viewer";

const ZOOMS = [1, 1.25, 1.5, 2, 3];
/** On a page narrower than this, in pixels, small print is too small. */
const READABLE = 480;
const ENLARGED = 2;
/** How soon to look again for a page that wasn't read yet. */
const NOT_YET_MS = 3_000;

export function PageViewer({
  documentId,
  page,
  pages,
  onPage,
  title,
  marks = [],
  active = null,
  end,
  onActive,
  filling,
  onPick,
  beside,
  ahead,
}: ViewerProps) {
  const client = useQueryClient();
  const scroller = useRef<HTMLDivElement>(null);
  const width = useWidth(scroller);
  const [chosen, setZoom] = useState<number | null>(null);
  const fitting = fittingWidth(width);
  const enlarged = fitting < READABLE ? ENLARGED : 1;
  const here = marks.filter((mark) => mark.page === page);
  const zoom = chosen ?? (here.some(({ name, box }) => box && name === active) ? enlarged : 1);
  const content = useQuery({
    ...pageQuery(documentId, page),
    refetchInterval: ({ state: { error } }) =>
      isProblem(error) && error.status === 404 ? NOT_YET_MS : false,
  });
  useAhead(ahead, width && fitting * (chosen ?? enlarged));

  useEffect(() => {
    for (const near of [page + 1, page - 1]) {
      if (near >= 1 && near <= pages) void client.prefetchQuery(pageQuery(documentId, near));
    }
  }, [client, documentId, page, pages]);

  // A new page is read from its top.
  // biome-ignore lint/correctness/useExhaustiveDependencies: this is about the page changing
  useEffect(() => {
    if (scroller.current) scroller.current.scrollTop = 0;
  }, [documentId, page]);

  return (
    <Frame
      word="page"
      at={page}
      of={pages}
      onGo={onPage}
      beside={beside}
      title={title ?? (content.data?.hard_to_read ? aboutPage(content.data) : null)}
      tools={<Zoom zoom={zoom} onZoom={setZoom} />}
      scroller={scroller}
    >
      {content.isError && !content.data ? (
        <div className="p-5">
          <ProblemNote error={content.error} onRetry={() => void content.refetch()} />
        </div>
      ) : !content.data || !width ? (
        <div className="p-5">
          <Loading what="page" />
          <Blank className="mx-auto aspect-[1/1.414] w-full max-w-[1100px] bg-wash" />
        </div>
      ) : (
        <div className="w-max min-w-full" style={{ padding: MARGIN }}>
          {content.data.error_message && (
            // As wide as the window and not as the page, which can be larger.
            <div className="sticky mb-5" style={{ left: MARGIN, width: width - 2 * MARGIN }}>
              <Notice look="wrong">This page couldn’t be read: {content.data.error_message}</Notice>
            </div>
          )}
          {/* Of a damaged page there is no picture. */}
          {content.data.error_code !== "corrupt_page" && (
            <PrintedPage
              key={page}
              documentId={documentId}
              content={content.data}
              width={Math.round(fitting * zoom)}
              marks={here}
              active={active}
              end={end}
              onActive={onActive}
              filling={filling}
              onPick={onPick}
              scroller={scroller}
            />
          )}
        </div>
      )}
    </Frame>
  );
}

function Zoom({ zoom, onZoom }: { zoom: number; onZoom: (zoom: number) => void }) {
  const step = ZOOMS.indexOf(zoom);
  return (
    <>
      <Hint text="Smaller">
        <Button
          look="quiet"
          size="small"
          icon={ZoomOut}
          label="Smaller"
          disabled={step === 0}
          onClick={() => onZoom(ZOOMS[step - 1] ?? 1)}
        />
      </Hint>
      <Hint text="Larger">
        <Button
          look="quiet"
          size="small"
          icon={ZoomIn}
          label="Larger"
          disabled={step === ZOOMS.length - 1}
          onClick={() => onZoom(ZOOMS[step + 1] ?? 1)}
        />
      </Hint>
      {zoom !== 1 && (
        <Hint text="Fit the page to the window">
          <Button
            look="quiet"
            size="small"
            icon={Minimize2}
            label="Fit the page to the window"
            onClick={() => onZoom(1)}
          />
        </Hint>
      )}
    </>
  );
}
