import type { Box, Word } from "@/lib/api/types";
import { wordsIn } from "./pick";

/** Pixels to the left, above, to the right and below. */
export type Room = [left: number, top: number, right: number, bottom: number];

/**
 * How far a frame around a value may stand off from it without covering a word next to it.
 * `line` is how thick the frame is, and `most` how far it stands off where nothing is near.
 */
export function roomAround(
  box: Box,
  words: readonly Word[],
  { width, height }: { width: number; height: number },
  line: number,
  most: number,
): Room {
  const [x0, y0, x1, y1] = box;
  const own = new Set(wordsIn(words, box));
  const gaps: Room = [Infinity, Infinity, Infinity, Infinity];
  const nearer = (side: 0 | 1 | 2 | 3, gap: number) => {
    gaps[side] = Math.min(gaps[side], gap);
  };
  for (const word of words) {
    if (own.has(word)) continue;
    const [, left, top, right, bottom] = word;
    if (left < x1 && right > x0) {
      if (top + bottom < y0 + y1) nearer(1, (y0 - bottom) * height);
      else nearer(3, (top - y1) * height);
    } else if (top < y1 && bottom > y0) {
      if (left + right < x0 + x1) nearer(0, (x0 - right) * width);
      else nearer(2, (left - x1) * width);
    }
  }
  return gaps.map((gap) => tidy(Math.min(most, Math.max(0, gap - line)))) as Room;
}

/** To a quarter of a pixel, which is as much as a screen can show. */
function tidy(pixels: number): number {
  return Math.round(pixels * 4) / 4;
}

/** Which end of something counts when there is no room for all of it. */
export type End = "start" | "end";

/**
 * Where to scroll to along one axis, so that what lies between `from` and `to` can be seen with
 * some room around it. Null if it can be seen already.
 */
export function scrolledTo(
  from: number,
  to: number,
  { at, size }: { at: number; size: number },
  room: number,
  end?: End,
): number | null {
  const [first, last] = [from - room, to + room];
  if (last - first <= size) {
    return first >= at && last <= at + size ? null : (from + to - size) / 2;
  }
  const wanted = { start: first, end: last - size, middle: (from + to - size) / 2 };
  const target = wanted[end ?? "middle"];
  return Math.abs(target - at) < 1 ? null : target;
}
