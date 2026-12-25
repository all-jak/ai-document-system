import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { HintProvider } from "@/components/hint";
import { Toasts } from "@/components/toast";
import { MeProvider } from "@/features/session/me";
import type { Role } from "@/lib/api/types";

/** Long enough for whatever would happen now to have happened. */
export const aMoment = () => act(() => new Promise<void>((resolve) => setTimeout(resolve, 40)));

/** Shows a part of the app to somebody who is signed in. */
export function show(part: ReactNode, role: Role = "reviewer") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const me = { id: "u", name: "Robin", email: "robin@example.com", role };
  const view = render(
    <QueryClientProvider client={client}>
      <MeProvider me={me}>
        <HintProvider>
          <Toasts>{part}</Toasts>
        </HintProvider>
      </MeProvider>
    </QueryClientProvider>,
  );
  return { ...view, client, user: userEvent.setup() };
}
