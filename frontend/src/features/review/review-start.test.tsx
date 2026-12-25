import { act, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fakeApi, problem } from "../../../tests/api";
import { router } from "../../../tests/navigation";
import { show } from "../../../tests/show";
import { ReviewStart } from "./review-start";

vi.mock("next/navigation", () => import("../../../tests/navigation"));
vi.mock("next/link", () => import("../../../tests/link"));

const api = fakeApi();

/** What the API says is first in line. */
function waiting(record_id: string | null, waiting = record_id ? 1 : 0) {
  api.answer({ "GET /v1/review/next": () => ({ record_id, document_id: "d", waiting }) });
}

beforeEach(() => {
  api.answer({ "GET /v1/stats": () => ({ documents: { queued: 2, processing: 1 } }) });
});
afterEach(() => vi.useRealTimers());

function Visits() {
  const [here, setHere] = useState(true);
  return (
    <>
      <button type="button" onClick={() => setHere(!here)}>
        Come or go
      </button>
      {here && <ReviewStart />}
    </>
  );
}

/** Opens the page, and can leave it and come back. */
function open() {
  const { user } = show(<Visits />);
  return { comeOrGo: () => user.click(screen.getByRole("button", { name: "Come or go" })) };
}

const nothing = () => screen.findByText("Nothing is waiting for you");

describe("starting to review", () => {
  it("opens the invoice that is first in line", async () => {
    waiting("a");
    open();
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/review/a"));
  });

  it("never opens the one that was first on the last visit", async () => {
    waiting("a");
    const { comeOrGo } = open();
    await waitFor(() => expect(router.replace).toHaveBeenCalled());
    await comeOrGo();
    router.replace.mockClear();
    waiting("b");
    await comeOrGo();
    await waitFor(() => expect(router.replace).toHaveBeenCalled());
    expect(router.replace.mock.calls).toEqual([["/review/b"]]);
  });

  it("asks again although nothing was waiting on the last visit", async () => {
    waiting(null);
    const { comeOrGo } = open();
    await nothing();
    await comeOrGo();
    waiting("b");
    await comeOrGo();
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/review/b"));
  });

  it("says so if the server can't tell, whatever it said before", async () => {
    waiting("a");
    const { comeOrGo } = open();
    await waitFor(() => expect(router.replace).toHaveBeenCalled());
    await comeOrGo();
    router.replace.mockClear();
    api.answer({ "GET /v1/review/next": () => problem(503, "busy", "The server is busy.") });
    await comeOrGo();
    expect(await screen.findByRole("alert")).toHaveTextContent("The server is busy.");
    expect(router.replace).not.toHaveBeenCalled();
  });

  it("takes nobody away from the page where nothing was waiting", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    waiting(null);
    open();
    await nothing();
    expect(screen.getByText(/3 files are still being read/)).toBeVisible();
    waiting("c", 4);
    act(() => vi.advanceTimersByTime(5_000));
    expect(await screen.findByText("4 invoices came in to review")).toBeVisible();
    expect(screen.getByRole("link", { name: "Start" })).toHaveAttribute("href", "/review/c");
    expect(router.replace).not.toHaveBeenCalled();

    api.answer({ "GET /v1/review/next": () => problem(503, "busy", "The server is busy.") });
    act(() => vi.advanceTimersByTime(5_000));
    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(screen.getByText("4 invoices came in to review")).toBeVisible();
  });
});
