import type { ReactNode } from "react";
import type { FileKind } from "@/lib/api/types";
import { isWorkbook } from "@/lib/kind";
import type { Ahead } from "./ahead";
import type { End } from "./geometry";
import type { Mark } from "./mark";
import { PageViewer } from "./page-viewer";
import { SheetViewer } from "./sheet-viewer";

export type ViewerProps = {
  documentId: string;
  page: number;
  pages: number;
  onPage: (page: number) => void;
  /** What is known about the page. A sheet speaks for itself. */
  title?: ReactNode;
  /** The values that were found in the file, with their places. */
  marks?: readonly Mark[];
  active?: string | null;
  /** Which end of it to show where there is no room for all of it, as for a line on a phone. */
  end?: End;
  onActive?: (name: string) => void;
  /** Name of the box that a click on a word or a cell fills in. */
  filling?: string | null;
  onPick?: (text: string) => void;
  /** Another file is shown next to this one, so keys are only for the one with the focus. */
  beside?: boolean;
  /** What will probably be looked at next, so that it is there at once. */
  ahead?: Ahead;
};

/** A file as it was received, one page or sheet at a time, with whatever is marked on it. */
export function Viewer({ kind, ...props }: ViewerProps & { kind: FileKind }) {
  return isWorkbook(kind) ? <SheetViewer {...props} /> : <PageViewer {...props} />;
}
