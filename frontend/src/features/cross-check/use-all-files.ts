"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, call, Problem } from "@/lib/api/client";
import { optionsQuery } from "@/lib/api/queries";
import type { Document, Documents } from "@/lib/api/types";
import { number } from "@/lib/format";
import { reasonAgainst } from "./comparable";

/** While this goes on, there is nothing to compare yet. */
export const allFilesKey = ["all files"] as const;

/**
 * Finds every file with a word in its name that can be compared, however many pages of the list
 * that takes. Without a word, that is every file.
 */
export function useAllFiles(onFound: (files: Document[]) => void) {
  const client = useQueryClient();
  return useMutation({
    mutationKey: allFilesKey,
    mutationFn: async (filename: string) => {
      const { max_files_per_comparison: most } = await client.ensureQueryData(optionsQuery);
      const files: Document[] = [];
      const others: Document[] = [];
      let before: string | null = null;
      do {
        const page: Documents = await call(
          api.GET("/v1/documents", {
            params: { query: { filename: filename || undefined, before, limit: 100 } },
          }),
        );
        for (const file of page.items) (reasonAgainst(file) ? others : files).push(file);
        if (files.length > most) throw tooMany(most);
        before = page.next;
      } while (before);
      return { files, others };
    },
    onSuccess: ({ files }) => onFound(files),
  });
}

function tooMany(most: number): Problem {
  return new Problem(
    `These are more than ${number(most)} files, which is the most for one side. Type more of the name to find fewer.`,
    { status: 422, code: "too_many_files" },
  );
}
