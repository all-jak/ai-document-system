"use client";

import type { Route } from "next";
import { useRouter } from "next/navigation";
import type { MouseEvent } from "react";

/** Makes a whole row lead where the link in it leads. Its text can still be selected. */
export function useRowLink(address: Route): (event: MouseEvent) => void {
  const router = useRouter();
  return (event) => {
    // A click on the link itself, or one that ends a selection, isn't meant for the row.
    const onLink = (event.target as Element).closest("a, button");
    if (!onLink && !getSelection()?.toString()) router.push(address);
  };
}
