"use client";

import { useQueries } from "@tanstack/react-query";
import { useVirtualizer } from "@tanstack/react-virtual";
import { type RefObject, useEffect, useState } from "react";
import { Loading } from "@/components/blank";
import { ProblemNote } from "@/components/problem-note";
import { pageQuery } from "@/lib/api/queries";
import type { PageContent } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { useThrottled } from "@/lib/use-throttled";
import type { Mark } from "./mark";
import { blockOf, blocksAround, cellAt, columnName, type Sheet, toGrid, widest } from "./sheet";

const ROW = 28;
const NUMBERS = 52;
/** Whoever drags the scroll bar passes a lot of rows that nobody needs to load. */
const LOOK_AGAIN_MS = 150;

const GROUNDS: Record<Mark["look"], string> = {
  look: "bg-marker",
  wrong: "bg-wrong-wash",
  person: "",
  read: "bg-wash",
  empty: "",
};
/** Around the cell in question there is another frame instead, as on a page. */
const FRAMES: Partial<Record<Mark["look"], string>> = {
  wrong: "outline-2 outline-wrong -outline-offset-2",
  person: "outline-2 outline-pen -outline-offset-2",
};
const IN_QUESTION = "outline-3 outline-ink-strong -outline-offset-3";

const cellsOf = (content: PageContent) => toGrid(content.cells);
const sum = (all: number, width: number) => all + width;

/** All rows of a sheet. Only those on screen exist, and only the blocks around them are loaded. */
export function SheetGrid({
  documentId,
  sheet,
  page,
  marks,
  active,
  onActive,
  filling,
  onPick,
  scroller,
}: {
  documentId: string;
  sheet: Sheet;
  /** The block to begin with when nothing is marked. */
  page: number;
  marks: readonly Mark[];
  active: string | null;
  onActive?: (name: string) => void;
  filling?: string | null;
  onPick?: (text: string) => void;
  scroller: RefObject<HTMLElement | null>;
}) {
  "use no memo"; // The virtualizer changes without telling React, which would be remembered away.
  const lit = marks.find((mark) => mark.name === active) ?? marks[0];
  const marked = lit?.cell ? (cellAt(lit.cell)?.row ?? null) : null;
  const start = marked ?? (sheet.blocks.find((block) => block.page === page)?.first ?? 1) - 1;

  const rows = useVirtualizer({
    count: sheet.rows,
    getScrollElement: () => scroller.current,
    estimateSize: () => ROW,
    overscan: 12,
    // The names of the columns stay above the rows.
    paddingStart: ROW,
    scrollPaddingStart: ROW,
  });
  useEffect(() => {
    if (scroller.current) scroller.current.scrollTop = 0;
  }, [scroller]);
  useEffect(() => {
    if (start > 0) rows.scrollToIndex(start, { align: marked === null ? "start" : "center" });
  }, [rows, start, marked]);

  const shown = rows.getVirtualItems();
  const first = shown[0]?.index ?? start;
  const near = blocksAround(sheet, first + 1, (shown.at(-1)?.index ?? first) + 1);
  const wanted = useThrottled(near.join(" "), LOOK_AGAIN_MS).split(" ").map(Number);
  const blocks = useQueries({
    queries: wanted.map((block) => ({ ...pageQuery(documentId, block), select: cellsOf })),
  });
  const grids = new Map(wanted.map((block, index) => [block, blocks[index]?.data]));
  const failed = blocks.find(({ isError, data }) => isError && !data);

  const [widths, setWidths] = useState<number[]>([]);
  const wide = widest(
    widths,
    blocks.map(({ data }) => data?.widths ?? []),
  );
  if (wide !== widths) setWidths(wide);

  // Down to the row was done above, this is about the column.
  const column = lit?.cell ? (cellAt(lit.cell)?.column ?? null) : null;
  const left = column === null ? null : wide.slice(0, column).reduce(sum, NUMBERS);
  const right = column === null || left === null ? null : left + (wide[column] ?? 0);
  useEffect(() => {
    const view = scroller.current;
    if (!view || left === null || right === null) return;
    const seen = left >= view.scrollLeft + NUMBERS && right <= view.scrollLeft + view.clientWidth;
    if (!seen) view.scrollLeft = (left + right - view.clientWidth - NUMBERS) / 2;
  }, [scroller, left, right]);

  const byCell = new Map(marks.map((mark) => [mark.cell, mark]));
  const before = (shown[0]?.start ?? ROW) - ROW;
  const after = rows.getTotalSize() - (shown.at(-1)?.end ?? rows.getTotalSize());

  return (
    <>
      {failed ? (
        <div className="sticky top-7 left-0 z-20 h-0">
          <ProblemNote
            error={failed.error}
            onRetry={() => void failed.refetch()}
            className="mx-4 translate-y-4"
          />
        </div>
      ) : (
        !wide.length && <Loading what="rows" />
      )}
      <table
        aria-label={sheet.name ?? "All rows"}
        aria-rowcount={sheet.rows + 1}
        className="table-fixed border-separate border-spacing-0 bg-paper text-sm figures"
        style={{ width: wide.reduce(sum, NUMBERS) }}
      >
        <colgroup>
          <col style={{ width: NUMBERS }} />
          {wide.map((width, column) => (
            <col key={columnName(column)} style={{ width }} />
          ))}
        </colgroup>
        <thead className="sticky top-0 z-10 bg-rail text-ink-strong text-xs">
          <tr aria-rowindex={1} style={{ height: ROW }}>
            <td className="sticky left-0 z-1 border-rule-strong border-r border-b bg-rail" />
            {wide.map((_, column) => (
              <th
                scope="col"
                key={columnName(column)}
                className="border-rule-strong border-r border-b font-normal"
              >
                {columnName(column)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <Space height={before} />
          {shown.map(({ index, key }) => {
            const grid = grids.get(blockOf(sheet, index + 1)?.page ?? 0);
            return (
              <tr key={key} aria-rowindex={index + 2} style={{ height: ROW }}>
                <th
                  scope="row"
                  className="sticky left-0 z-1 border-rule-strong border-r border-b bg-rail font-normal text-ink-strong text-xs"
                >
                  {index + 1}
                </th>
                {wide.map((_, column) => {
                  const name = columnName(column);
                  if (!grid) return <td key={name} className={cell} />;
                  const mark = byCell.get(`${name}${index + 1}`);
                  const text = grid.text(index, column);
                  const mayPick = Boolean(filling && onPick && text);
                  return (
                    // biome-ignore lint/a11y/useKeyWithClickEvents: a shortcut for the mouse, with a keyboard the value is typed into the form
                    <td
                      key={name}
                      title={mayPick ? `Use as ${filling?.toLowerCase()}` : text}
                      onMouseDown={(event) => (mayPick || mark) && event.preventDefault()}
                      onClick={() => {
                        if (mayPick) onPick?.(text);
                        else if (mark) onActive?.(mark.name);
                      }}
                      className={cx(
                        cell,
                        grid.isNumber(index, column) && "text-right",
                        mark && GROUNDS[mark.look],
                        mark && (mark.name === active ? IN_QUESTION : FRAMES[mark.look]),
                        mayPick && "cursor-crosshair hover:bg-pen-wash",
                        !mayPick && mark && "cursor-pointer",
                      )}
                    >
                      {text}
                    </td>
                  );
                })}
              </tr>
            );
          })}
          <Space height={after} />
        </tbody>
      </table>
    </>
  );
}

const cell = "truncate border-rule border-r border-b px-2 leading-[27px] text-print";

/** The room that rows take up while they are off screen. */
function Space({ height }: { height: number }) {
  return (
    height > 0 && (
      <tr style={{ height }}>
        <td />
      </tr>
    )
  );
}
