"use client";

import { type PointerEvent, type RefObject, useEffect, useRef, useState } from "react";
import { Blank } from "@/components/blank";
import { pageImage } from "@/lib/api/queries";
import type { Box, PageContent } from "@/lib/api/types";
import { cx } from "@/lib/cx";
import { type End, type Room, roomAround, scrolledTo } from "./geometry";
import type { Mark } from "./mark";
import { around, textIn, wordAt, wordsIn } from "./pick";

/** Pictures come in steps of this many pixels, so that zooming a little doesn't fetch a new one. */
const STEP = 400;
const LARGEST = 2400;
const LEAST_DRAG = 0.008;

/** Around the page, in pixels. */
export const MARGIN = 20;
/** Wider than this, a page is easier to read when it doesn't fill the window. */
const WIDEST = 1100;

/** How wide a page is shown in a window of this width. */
export function fittingWidth(width: number): number {
  return Math.min(WIDEST, Math.max(240, width - 2 * MARGIN));
}

/** How wide a picture to ask for, to fill this many pixels of the page. */
export function pictureWidth(width: number): number {
  return Math.min(LARGEST, Math.ceil((width * devicePixelRatio) / STEP) * STEP);
}

type Props = {
  documentId: string;
  content: PageContent;
  /** On screen, in pixels. */
  width: number;
  marks: readonly Mark[];
  active: string | null;
  end?: End;
  onActive?: (name: string) => void;
  /** Name of the box that a click on a word fills in. Without one, words can't be picked. */
  filling?: string | null;
  onPick?: (text: string) => void;
  scroller: RefObject<HTMLElement | null>;
};

type Point = { x: number; y: number };

export function PrintedPage(props: Props) {
  const { documentId, content, width, marks, active, end, scroller } = props;
  const paper = useRef<HTMLDivElement>(null);
  const [shown, setShown] = useState<"loading" | "ready" | "failed">("loading");
  const measured = content.width && content.height ? content.width / content.height : null;
  const ratio = measured ?? 1 / Math.SQRT2;
  const lit = marks.find((mark) => mark.name === active);
  useInView(scroller, paper, lit?.box ?? null, width, end);

  return (
    <div
      ref={paper}
      className="relative mx-auto bg-paper outline outline-rule-strong"
      style={{ width, aspectRatio: ratio }}
    >
      {shown === "loading" && <Blank className="absolute inset-0 bg-wash" />}
      {shown === "failed" ? (
        <p className="absolute inset-x-0 top-0 p-8 text-center text-ink-strong">
          The picture of this page can’t be shown.
        </p>
      ) : (
        // biome-ignore lint/performance/noImgElement: the API already sends it in the right size, and only to people who are signed in
        <img
          src={pageImage(documentId, content.number, pictureWidth(width))}
          alt={`Page ${content.number} as it was received`}
          draggable={false}
          onLoad={() => setShown("ready")}
          onError={() => setShown("failed")}
          className={cx(
            "absolute inset-0 h-full w-full select-none transition-opacity duration-150",
            !measured && "object-contain",
            shown === "loading" && "opacity-0",
          )}
        />
      )}
      {marks.map(({ box, ...mark }) => {
        if (!box) return null;
        const isLit = mark.name === active;
        const line = isLit || mark.look === "wrong" || mark.look === "person" ? 2 : 1;
        const size = { width, height: width / ratio };
        const room = roomAround(box, content.words, size, line, isLit ? 4 : 2);
        return <MarkOn key={mark.name} {...mark} active={isLit} style={place(box, room)} />;
      })}
      <Pointing {...props} />
    </div>
  );
}

function place([x0, y0, x1, y1]: Box, room: Room): Record<string, string> {
  const [left, top, right, bottom] = room;
  return {
    left: `calc(${x0 * 100}% - ${left}px)`,
    top: `calc(${y0 * 100}% - ${top}px)`,
    width: `calc(${(x1 - x0) * 100}% + ${left + right}px)`,
    height: `calc(${(y1 - y0) * 100}% + ${top + bottom}px)`,
  };
}

const evenly = (room: number): Room => [room, room, room, room];

const INKS: Record<Mark["look"], string> = {
  look: "bg-marker",
  wrong: "outline-2 outline-wrong",
  person: "outline-2 outline-pen",
  read: "outline-1 outline-rule-strong",
  empty: "",
};

/** The one that is being looked at has the frame of its box in the form, and the same tint. */
const LIT: Record<Mark["look"], string> = {
  look: "bg-marker-wash",
  wrong: "bg-wrong-wash",
  person: "bg-pen-wash",
  read: "",
  empty: "",
};

function MarkOn({
  name,
  look,
  active,
  style,
}: Pick<Mark, "name" | "look"> & { active: boolean; style: Record<string, string> }) {
  const line = name.startsWith("line_items");
  // Every line of a table with a frame around it would hide the table, and a currency is only a
  // sign beside some amount.
  if (!active && look === "read" && (line || name === "currency")) return null;
  // Faint print is hard enough to read without a whole line of strong colour over it.
  const ink = line && look === "look" ? LIT.look : INKS[look];
  return (
    <span
      aria-hidden
      className={cx(
        "absolute mix-blend-multiply",
        active ? cx("z-10 outline-2 outline-ink-strong", LIT[look]) : ink,
      )}
      style={style}
    />
  );
}

/** What happens under the pointer: words light up to be picked, and marks lead to their box. */
function Pointing({ content, marks, onActive, filling, onPick }: Props) {
  const { words } = content;
  const [over, setOver] = useState<Point | null>(null);
  const [start, setStart] = useState<Point | null>(null);

  const mayPick = Boolean(filling && onPick);
  const dragged = start && over ? rectangle(start, over) : null;
  const chosen = dragged ? wordsIn(words, dragged) : [];
  const under = !start && over && mayPick ? wordAt(words, over.x, over.y) : null;
  const word = under === null ? undefined : words[under];
  const mark = over && !start && !mayPick ? markAt(marks, over) : undefined;

  function point(event: PointerEvent<HTMLElement>): Point {
    const area = event.currentTarget.getBoundingClientRect();
    return {
      x: (event.clientX - area.left) / area.width,
      y: (event.clientY - area.top) / area.height,
    };
  }

  function finish(event: PointerEvent<HTMLElement>) {
    const at = point(event);
    setStart(null);
    // The other buttons of a mouse open a menu or scroll.
    if (event.button !== 0) return;
    const area = start && rectangle(start, at);
    if (area && mayPick) {
      const text = textIn(words, area);
      if (text) onPick?.(text);
      return;
    }
    const single = mayPick ? wordAt(words, at.x, at.y) : null;
    if (single !== null) onPick?.(words[single]?.[0] ?? "");
    else {
      const hit = markAt(marks, at);
      if (hit) onActive?.(hit.name);
    }
  }

  const frame = dragged ?? (word && around([word]));
  return (
    <>
      {chosen.map((each) => (
        <span
          aria-hidden
          key={`${each[1]}-${each[2]}`}
          className="absolute bg-pen/20"
          style={place([each[1], each[2], each[3], each[4]], evenly(1))}
        />
      ))}
      {frame && (
        <span
          aria-hidden
          className={cx("absolute z-10 outline-2 outline-pen", dragged && "outline-dashed")}
          style={place(frame, evenly(dragged ? 0 : 3))}
        >
          <span className="absolute bottom-full -left-[3px] mb-[3px] whitespace-nowrap bg-pen px-1.5 py-0.5 font-medium text-paper text-xs">
            Use as {filling?.toLowerCase()}
          </span>
        </span>
      )}
      {/* biome-ignore lint/a11y/noStaticElementInteractions: a shortcut for the mouse, with a keyboard the value is typed */}
      <div
        className={cx(
          "absolute inset-0 z-20",
          mayPick ? "cursor-crosshair" : mark ? "cursor-pointer" : "cursor-default",
        )}
        // Keeps the focus in the box that is being filled in.
        onPointerDown={(event) => {
          event.preventDefault();
          if (event.pointerType === "mouse" && event.button === 0) {
            event.currentTarget.setPointerCapture(event.pointerId);
            setStart(point(event));
          }
        }}
        onMouseDown={(event) => event.preventDefault()}
        onPointerMove={(event) => event.pointerType === "mouse" && setOver(point(event))}
        onPointerLeave={() => setOver(null)}
        onPointerCancel={() => setStart(null)}
        onPointerUp={finish}
      />
    </>
  );
}

/** Null for a movement so small that a click was meant. */
function rectangle(a: Point, b: Point): Box | null {
  if (Math.abs(a.x - b.x) < LEAST_DRAG && Math.abs(a.y - b.y) < LEAST_DRAG) return null;
  return [Math.min(a.x, b.x), Math.min(a.y, b.y), Math.max(a.x, b.x), Math.max(a.y, b.y)];
}

function markAt(marks: readonly Mark[], { x, y }: Point): Mark | undefined {
  const hits = marks.filter(
    ({ box }) => box && x >= box[0] && x <= box[2] && y >= box[1] && y <= box[3],
  );
  // Of several, the smallest one is meant.
  const size = ({ box }: Mark) => (box ? (box[2] - box[0]) * (box[3] - box[1]) : 1);
  return hits.sort((a, b) => size(a) - size(b))[0];
}

/** Brings the active mark into the visible part of the page, and only if it isn't there. */
function useInView(
  scroller: RefObject<HTMLElement | null>,
  paper: RefObject<HTMLElement | null>,
  box: Box | null,
  width: number,
  end?: End,
) {
  const [x0 = 0, y0 = 0, x1 = 0, y1 = 0] = box ?? [];
  const wanted = box !== null;
  /** A page opens where the mark is. From there on one can see which way it goes to the next. */
  const opened = useRef(false);
  useEffect(() => {
    const [view, page] = [scroller.current, paper.current];
    if (!view || !page || !width || !wanted) return;
    const across = { at: view.scrollLeft, size: view.clientWidth };
    const down = { at: view.scrollTop, size: view.clientHeight };
    const { offsetLeft, offsetTop, offsetWidth, offsetHeight } = page;
    const [left, right] = [offsetLeft + x0 * offsetWidth, offsetLeft + x1 * offsetWidth];
    const [top, bottom] = [offsetTop + y0 * offsetHeight, offsetTop + y1 * offsetHeight];
    const to = {
      left: scrolledTo(left, right, across, 8, end),
      top: scrolledTo(top, bottom, down, 48),
    };
    const calm = !opened.current || matchMedia("(prefers-reduced-motion: reduce)").matches;
    opened.current = true;
    if (to.left === null && to.top === null) return;
    view.scrollTo({
      left: to.left ?? across.at,
      top: to.top ?? down.at,
      behavior: calm ? "auto" : "smooth",
    });
  }, [scroller, paper, wanted, x0, y0, x1, y1, width, end]);
}
