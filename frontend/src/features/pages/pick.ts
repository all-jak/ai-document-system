import type { Box, Word } from "@/lib/api/types";

const NEAR = 0.006;

export function wordAt(words: readonly Word[], x: number, y: number): number | null {
  let nearest: number | null = null;
  let distance = NEAR;
  for (const [index, [, x0, y0, x1, y1]] of words.entries()) {
    const away = Math.max(x0 - x, x - x1, y0 - y, y - y1, 0);
    if (away < distance) {
      nearest = index;
      distance = away;
    }
  }
  return nearest;
}

export function wordsIn(words: readonly Word[], [x0, y0, x1, y1]: Box): Word[] {
  const inside = words.filter(([, left, top, right, bottom]) => {
    const [x, y] = [(left + right) / 2, (top + bottom) / 2];
    return x >= x0 && x <= x1 && y >= y0 && y <= y1;
  });
  return inReadingOrder(inside);
}

/** The words in a rectangle as one text, line by line. */
export function textIn(words: readonly Word[], box: Box): string {
  return wordsIn(words, box)
    .map(([text]) => text)
    .join(" ");
}

function inReadingOrder(words: Word[]): Word[] {
  const middle = ([, , top, , bottom]: Word) => (top + bottom) / 2;
  const lines: Word[][] = [];
  for (const word of words.toSorted((a, b) => middle(a) - middle(b))) {
    const line = lines.at(-1);
    const first = line?.[0];
    if (line && first && middle(word) - middle(first) < (first[4] - first[2]) / 2) line.push(word);
    else lines.push([word]);
  }
  return lines.flatMap((line) => line.toSorted((a, b) => a[1] - b[1]));
}

export function around(words: readonly Word[]): Box | null {
  if (!words.length) return null;
  return [
    Math.min(...words.map((word) => word[1])),
    Math.min(...words.map((word) => word[2])),
    Math.max(...words.map((word) => word[3])),
    Math.max(...words.map((word) => word[4])),
  ];
}
