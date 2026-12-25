import { useLayoutEffect, useRef, useState } from "react";

/**
 * The same functions every time, which do what the latest ones do. Whatever is given these needn't
 * be drawn again only because somebody has made the functions anew.
 */
export function useSteady<T extends Record<string, (...args: never[]) => void>>(functions: T): T {
  const latest = useRef(functions);
  useLayoutEffect(() => {
    latest.current = functions;
  });
  const [steady] = useState(
    () =>
      Object.fromEntries(
        Object.keys(functions).map((name) => [
          name,
          (...args: never[]) => latest.current[name]?.(...args),
        ]),
      ) as T,
  );
  return steady;
}
