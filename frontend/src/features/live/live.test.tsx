import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { act, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { documentQuery, pageQuery, statsQuery } from "@/lib/api/queries";
import { fakeApi } from "../../../tests/api";
import { aDocument, aPage } from "../../../tests/samples";
import { LiveUpdates, usePolling } from "./live";
import type { News } from "./progress";

const api = fakeApi();
const reading = aDocument({ status: "processing", pages_done: 1 });
const PATH = `/v1/documents/${reading.id}`;

/** Stands in for a connection that stays open. The test is the server. */
class Stream extends EventTarget {
  static readonly CLOSED = 2;
  static all: Stream[] = [];
  static get last(): Stream {
    return Stream.all.at(-1) as Stream;
  }
  readyState = 0;
  onmessage: ((event: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(readonly url: string) {
    super();
    Stream.all.push(this);
  }
  close() {
    this.readyState = Stream.CLOSED;
  }
  isReady() {
    this.readyState = 1;
    this.dispatchEvent(new Event("ready"));
  }
  tell(news: News) {
    this.onmessage?.({ data: JSON.stringify(news) });
  }
  breaks({ forGood = false } = {}) {
    this.readyState = forGood ? Stream.CLOSED : 0;
    this.onerror?.();
  }
}

function Page() {
  const poll = usePolling(true);
  useQuery({ ...statsQuery, refetchInterval: poll });
  const file = useQuery(documentQuery(reading.id));
  useQuery(pageQuery(reading.id, 1));
  return (
    <p>
      {file.data?.status} {file.data?.pages_done}
    </p>
  );
}

/** Lets time pass, and whatever happens in it. */
const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const asked = (path: string) => api.asked.filter((one) => one.path === path).length;

async function open() {
  let stored = reading;
  api.answer({
    "GET /v1/stats": () => ({}),
    [`GET ${PATH}`]: () => stored,
    [`GET ${PATH}/pages/1`]: () => ({ ...aPage(), words: [], cells: [] }),
  });
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: 30_000 } } });
  const view = render(
    <QueryClientProvider client={client}>
      <LiveUpdates>
        <Page />
      </LiveUpdates>
    </QueryClientProvider>,
  );
  await wait(100);
  expect(view.container).toHaveTextContent("processing");
  return { ...view, finish: () => (stored = { ...reading, status: "completed" }) };
}

function look(hidden: boolean) {
  vi.spyOn(document, "hidden", "get").mockReturnValue(hidden);
  document.dispatchEvent(new Event("visibilitychange"));
}

beforeEach(() => {
  Stream.all = [];
  vi.stubGlobal("EventSource", Stream);
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("live updates", () => {
  it("show what has happened to a file", async () => {
    const { container } = await open();
    act(() => Stream.last.isReady());
    await wait(10_000);
    const before = asked(PATH);
    act(() => Stream.last.tell({ ...reading, stage: "extract", pages_done: 3 }));
    await wait(300);
    expect(container).toHaveTextContent("processing 3");
    expect(asked(PATH)).toBe(before);
  });

  it("fetch everything about a file again once it was read, what is on its pages too", async () => {
    const { finish } = await open();
    act(() => Stream.last.isReady());
    await wait(10_000);
    api.asked.length = 0;
    act(() => Stream.last.tell(finish()));
    await wait(300);
    expect(asked(PATH)).toBe(1);
    expect(asked(`${PATH}/pages/1`)).toBe(1);
  });

  it("miss nothing that happened before they were there", async () => {
    const { container, finish } = await open();
    finish();
    act(() => Stream.last.isReady());
    await wait(3_000);
    expect(container).toHaveTextContent("completed");
  });

  it("miss nothing that happened during a break", async () => {
    const { container, finish } = await open();
    act(() => Stream.last.isReady());
    await wait(10_000);
    act(() => Stream.last.breaks());
    finish();
    act(() => Stream.last.isReady());
    await wait(1_000);
    expect(container).toHaveTextContent("completed");
  });

  it("don't ask again for every one of many files that are finished", async () => {
    await open();
    act(() => Stream.last.isReady());
    await wait(10_000);
    const before = asked("/v1/stats");
    for (let number = 0; number < 100; number++) {
      act(() => Stream.last.tell({ ...reading, id: `file ${number}`, status: "completed" }));
      await wait(50);
    }
    expect(asked("/v1/stats") - before).toBeLessThanOrEqual(3);
    // The last ones count as well.
    await wait(3_000);
    expect(asked("/v1/stats") - before).toBeLessThanOrEqual(4);
  });

  it("are replaced by regular questions while there is no connection", async () => {
    await open();
    const before = asked("/v1/stats");
    await wait(10_500);
    expect(asked("/v1/stats") - before).toBe(2);
    act(() => Stream.last.isReady());
    await wait(3_000);
    const connected = asked("/v1/stats");
    await wait(30_000);
    expect(asked("/v1/stats")).toBe(connected);
  });

  it("try again after a refusal, less and less often", async () => {
    await open();
    act(() => Stream.last.breaks({ forGood: true }));
    await wait(1_900);
    expect(Stream.all).toHaveLength(1);
    await wait(200);
    expect(Stream.all).toHaveLength(2);
    act(() => Stream.last.breaks({ forGood: true }));
    await wait(3_900);
    expect(Stream.all).toHaveLength(2);
    await wait(200);
    expect(Stream.all).toHaveLength(3);
  });

  it("rest while nobody looks, and are there again when somebody does", async () => {
    await open();
    const [first] = Stream.all;
    act(() => look(true));
    await wait(61_000);
    expect(first?.readyState).toBe(Stream.CLOSED);
    act(() => look(false));
    expect(Stream.all).toHaveLength(2);
  });

  it("end with the page", async () => {
    const { unmount } = await open();
    unmount();
    expect(Stream.last.readyState).toBe(Stream.CLOSED);
  });
});
