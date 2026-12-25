"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { Route } from "next";
import { useRouter } from "next/navigation";
import { api, call } from "@/lib/api/client";
import { comparisonsKey } from "@/lib/api/queries";

type Sides = Record<"left" | "right", readonly { id: string }[]>;

/** Compares two sets of files, and opens the report as soon as it is there. */
export function useCompare() {
  const client = useQueryClient();
  const router = useRouter();
  return useMutation({
    mutationFn: ({ left, right }: Sides) =>
      call(
        api.POST("/v1/comparisons", {
          body: { name: "", left: left.map(({ id }) => id), right: right.map(({ id }) => id) },
        }),
      ),
    onSuccess: ({ id }) => {
      void client.invalidateQueries({ queryKey: comparisonsKey });
      router.push(`/cross-check/${id}` as Route);
    },
  });
}
