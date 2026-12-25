import { type SyntheticEvent, useLayoutEffect, useState } from "react";

/** Up to this far apart, Windows takes two clicks for one double click. */
const PAUSE_MS = 500;

export type Guard = {
  /** What can be pressed now. If that is something new, it takes a while until a press counts. */
  show: (what: string) => void;
  /** Something moved to where the next press will land. */
  restart: () => void;
  isTooSoon: () => boolean;
  /** Whether a press counts. If it does, the next one has to keep its distance too. */
  isMeant: () => boolean;
  /** For `onClickCapture` around some buttons: a press that doesn't count reaches none of them. */
  sift: (press: SyntheticEvent) => void;
};

function createGuard(): Guard {
  let shown: string | null = null;
  let since = performance.now();
  const restart = () => {
    since = performance.now();
  };
  const isTooSoon = () => performance.now() - since < PAUSE_MS;
  const isMeant = () => {
    if (isTooSoon()) return false;
    restart();
    return true;
  };
  return {
    show: (what) => {
      if (what !== shown) restart();
      shown = what;
    },
    restart,
    isTooSoon,
    isMeant,
    sift: (press) => {
      if (isMeant()) return;
      press.preventDefault();
      press.stopPropagation();
    },
  };
}

/**
 * Keeps the second half of a double click, or a key pressed once too often, from hitting whatever
 * has just taken the place of what was pressed.
 */
export function useGuard(what: string): Guard {
  const [guard] = useState(createGuard);
  useLayoutEffect(() => guard.show(what), [guard, what]);
  return guard;
}
