import type { Box } from "@/lib/api/types";

/**
 * How a value is marked, in the form and on the page alike: read in black, a person's in blue,
 * highlighted when it needs a look, red when it doesn't add up.
 */
export type Look = "read" | "person" | "look" | "wrong" | "empty";

/** A value where it was found: in a rectangle of a printed page, or in a cell of a sheet. */
export type Mark = {
  name: string;
  label: string;
  look: Look;
  page: number;
  box: Box | null;
  cell: string | null;
};
