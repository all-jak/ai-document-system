import { type FocusEvent, useEffect, useRef } from "react";

/**
 * Buttons come and go with what can be done, and are switched off while the app is `busy`. The one
 * that was pressed gets the keyboard back as soon as it can be pressed again. If it is gone,
 * `goOn` puts the keyboard where it goes on from, which would be the top of the page otherwise.
 */
export function useKeptFocus(busy: boolean, goOn: () => void) {
  const last = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!last.current || busy) return;
    const at = document.activeElement;
    const isLost = !at || at === document.body || at.matches(":disabled");
    if (!isLost) return;
    if (canBePressed(last.current)) last.current.focus();
    else goOn();
  });

  return {
    onFocus: ({ target }: FocusEvent<HTMLElement>) => {
      last.current = target;
    },
    onBlur: ({ target }: FocusEvent<HTMLElement>) => {
      // Nobody has left a button that was switched off. Whoever did leave isn't called back.
      if (!target.matches(":disabled")) last.current = null;
    },
  };
}

function canBePressed(button: HTMLElement): boolean {
  return button.isConnected && !button.matches(":disabled");
}
