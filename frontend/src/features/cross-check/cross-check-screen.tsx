"use client";

import { useQuery } from "@tanstack/react-query";
import { useRights } from "@/features/session/me";
import { documentQuery } from "@/lib/api/queries";
import { useQueryState } from "@/lib/use-query-state";
import { Earlier } from "./earlier";
import { type Given, NewCheck } from "./new-check";

/** The file that somebody came from, which is asked for by its id. */
function useFile(id: string | null): Given {
  const { data, isLoading } = useQuery({ ...documentQuery(id ?? ""), enabled: id !== null });
  return { file: data, isComing: isLoading };
}

/** Two sets of files against each other, such as invoices and the ledger. */
export function CrossCheckScreen() {
  const { review: mayCompare } = useRights();
  const [params] = useQueryState();
  const first = useFile(mayCompare ? params.get("check") : null);
  const second = useFile(mayCompare ? params.get("against") : null);

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5 px-4 py-6 sm:px-8">
      <h1 className="font-semibold text-2xl">Cross-check</h1>
      {mayCompare && <NewCheck first={first} second={second} />}
      <section aria-labelledby="earlier" className="mt-3 flex flex-col gap-3">
        <h2 id="earlier" className={mayCompare ? "font-semibold text-lg" : "sr-only"}>
          Earlier cross-checks
        </h2>
        <Earlier mayCompare={mayCompare} />
      </section>
    </div>
  );
}
