import { MutationObserver, onlineManager, QueryObserver } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Problem } from "./api/client";
import { queryClient } from "./query-client";

describe("when the browser says that there is no network", () => {
  beforeEach(() => onlineManager.setOnline(false));
  afterEach(() => onlineManager.setOnline(true));

  it("asks all the same, because the server may be on this very computer", async () => {
    const queryFn = vi.fn(async () => "an invoice");
    void queryClient().fetchQuery({ queryKey: ["asked"], queryFn });
    await vi.waitFor(() => expect(queryFn).toHaveBeenCalled());
  });

  it("says that something couldn't be saved, and doesn't save it some time later", async () => {
    const mutationFn = vi.fn(async () => {
      throw new Problem("There is no connection.", { status: 0, code: "offline" });
    });
    const save = new MutationObserver(queryClient(), { mutationFn });
    save.mutate().catch(() => {});
    await vi.waitFor(() => expect(save.getCurrentResult().status).toBe("error"));
    onlineManager.setOnline(true);
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(mutationFn).toHaveBeenCalledTimes(1);
  });

  it("brings the page up to date once the network is back", async () => {
    const queryFn = vi.fn(async () => "an invoice");
    const client = queryClient();
    client.mount();
    const queryKey = ["shown"];
    const shown = new QueryObserver(client, { queryKey, queryFn, staleTime: 0 });
    const leave = shown.subscribe(() => {});
    await vi.waitFor(() => expect(shown.getCurrentResult().isSuccess).toBe(true));
    onlineManager.setOnline(true);
    await vi.waitFor(() => expect(queryFn).toHaveBeenCalledTimes(2));
    leave();
    client.unmount();
  });
});
