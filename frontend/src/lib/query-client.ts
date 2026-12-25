import { isServer, MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";
import { noticeIfRefused } from "@/features/session/ended";
import { isProblem } from "./api/client";

function create(): QueryClient {
  return new QueryClient({
    queryCache: new QueryCache({ onError: noticeIfRefused }),
    mutationCache: new MutationCache({ onError: noticeIfRefused }),
    // Without a network the default is to wait in silence, even for a server on this very computer.
    // Whoever saves something then should be told that it didn't work.
    defaultOptions: {
      mutations: { networkMode: "always" },
      queries: {
        networkMode: "always",
        refetchOnReconnect: true,
        staleTime: 30_000,
        // A refusal stays a refusal. Only a lost connection or a busy server is worth another go.
        retry: (failures, error) =>
          failures < 2 && (!isProblem(error) || error.status === 0 || error.status >= 500),
      },
    },
  });
}

let shared: QueryClient | undefined;

/** One for the browser, and a new one for each request on the server. */
export function queryClient(): QueryClient {
  if (isServer) return create();
  shared ??= create();
  return shared;
}
