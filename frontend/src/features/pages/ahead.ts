"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { pageImage, pageQuery, pagesQuery } from "@/lib/api/queries";
import type { FileKind } from "@/lib/api/types";
import { isWorkbook } from "@/lib/kind";
import { pictureWidth } from "./printed-page";

export type Ahead = { documentId: string; kind: FileKind; page: number };

/** Loads what will probably be looked at next. A page will be this wide, in pixels. */
export function useAhead(ahead: Ahead | undefined, width: number) {
  const client = useQueryClient();
  const { documentId, kind, page } = ahead ?? {};
  useEffect(() => {
    if (!width || !documentId || !kind || !page) return;
    // If something goes wrong, it is asked for again when somebody gets there.
    void client.prefetchQuery(pageQuery(documentId, page));
    if (isWorkbook(kind)) void client.prefetchQuery(pagesQuery(documentId));
    else new Image().src = pageImage(documentId, page, pictureWidth(width));
  }, [client, documentId, kind, page, width]);
}
