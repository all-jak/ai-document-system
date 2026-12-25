"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { messageOf } from "@/components/problem-note";
import { tell, warn } from "@/components/toast";
import { api, call } from "@/lib/api/client";
import { documentKey, documentsKey, jobsKey, statsKey } from "@/lib/api/queries";
import { count, number } from "@/lib/format";
import type { FailedFile } from "./steps";

/** Starts files again in which something has failed. What worked stays as it is. */
export function useTryAgain() {
  const client = useQueryClient();
  const onError = (error: Error) => warn(messageOf(error));
  // Until the lists are new, the buttons stay busy.
  const onSettled = () =>
    Promise.all(
      [documentsKey, statsKey, jobsKey].map((queryKey) => client.invalidateQueries({ queryKey })),
    );

  const one = useMutation({
    mutationFn: ({ job }: FailedFile) =>
      call(api.POST("/v1/jobs/{job_id}/retry", { params: { path: { job_id: job } } })),
    onSuccess: (document, { filename }) => {
      client.setQueryData(documentKey(document.id), document);
      tell(`Trying again: ${filename}`);
    },
    onError,
    onSettled,
  });

  const all = useMutation({
    mutationFn: () => call(api.POST("/v1/jobs/retry")),
    onSuccess: ({ documents, left }) => {
      const rest = left === 1 ? "1 more is" : `${number(left)} more are`;
      tell(
        `Trying ${count(documents, "file")} again.${left ? ` ${rest} left for another go.` : ""}`,
      );
    },
    onError,
    onSettled,
  });

  return { one, all };
}
