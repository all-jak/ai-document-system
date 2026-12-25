import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Job, Role, Stats } from "@/lib/api/types";
import { fakeApi, problem } from "../../../tests/api";
import { aDocument, aJob } from "../../../tests/samples";
import { show } from "../../../tests/show";
import { ActivityScreen } from "./activity-screen";

vi.mock("next/navigation", () => import("../../../tests/navigation"));
vi.mock("next/link", () => import("../../../tests/link"));

const api = fakeApi();

const broken = aJob({
  id: "j1",
  document_id: "broken",
  filename: "broken.pdf",
  kind: "inspect",
  first_page: null,
  last_page: null,
  error_message: "The PDF is damaged and can't be opened.",
});
const lost = aJob({ id: "j2", document_id: "long", filename: "long.pdf", attempt: 4 });

type Work = { failed: Job[]; running: Job[]; queued: Job[]; wait: number; down: boolean };

/** Opens the screen. What it returns as `now` can be changed while the screen is open. */
function open(work: Partial<Work> = {}, { role = "reviewer" as Role, query = "" } = {}) {
  history.replaceState(null, "", `/activity${query}`);
  const now: Work = { failed: [], running: [], queued: [], wait: 0, down: false, ...work };
  const numbers = (): Stats => ({
    documents: {},
    records: {},
    steps: {
      running: now.running.length,
      waiting: now.queued.length,
      failed: now.failed.length,
      files_with_failures: new Set(now.failed.map((job) => job.document_id)).size,
      longest_wait: now.wait,
    },
    last_day: { documents: 12, failed: 2, pages: 74, median_seconds: 3.14 },
  });
  api.answer({
    "GET /v1/stats": () =>
      now.down ? problem(503, "unavailable", "The database can't be reached.") : numbers(),
    "GET /v1/jobs": ({ query: asked }) => ({
      items: now[new URLSearchParams(asked).get("status") as "failed" | "running" | "queued"],
      next: null,
    }),
    "POST /v1/jobs/j1/retry": () => {
      now.failed = now.failed.filter((job) => job.document_id !== "broken");
      return { ...aDocument({ id: "broken", status: "queued" }), issues: [] };
    },
    "POST /v1/jobs/retry": () => {
      now.failed = [];
      return { documents: 2, left: 35 };
    },
  });
  return { now, ...show(<ActivityScreen />, role) };
}

const rows = async () => (await screen.findAllByRole("row")).slice(1);

describe("the activity screen", () => {
  it("says how the last day went", async () => {
    open();
    expect(await screen.findByText(/^10 files with/)).toHaveTextContent(
      "10 files with 74 pages were read in the last 24 hours. Half of them took less than 3.1 s. 2 more failed.",
    );
  });

  it("explains itself when it can't be loaded, and tries again", async () => {
    const { user, now } = open({ down: true });
    expect(await screen.findByRole("alert")).toHaveTextContent("The database can't be reached.");
    now.down = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/^10 files with/)).toBeVisible();
  });
});

describe("what has failed", () => {
  it("comes first, by file, with what happened and why", async () => {
    open({ failed: [lost, broken], running: [aJob({ id: "j3", status: "running" })] });
    expect(await screen.findByRole("button", { name: /Failed 2/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    const [first, second] = await rows();
    expect(first).toHaveTextContent(/Reading pages.1–4.*The worker stopped before it was finished/);
    expect(first).toHaveTextContent("Tried 4 times");
    expect(second).toHaveTextContent(/Opening the file.*The PDF is damaged and can't be opened/);
    expect(second).not.toHaveTextContent("Tried");
    expect(screen.getByRole("link", { name: "broken.pdf" })).toHaveAttribute(
      "href",
      "/documents/broken",
    );
  });

  it("can be tried again, and is off the list then", async () => {
    const { user } = open({ failed: [lost, broken] });
    const row = (await screen.findByRole("link", { name: "broken.pdf" })).closest("tr");
    await user.click(
      within(row as HTMLElement).getByRole("button", { name: "Try again: broken.pdf" }),
    );
    await waitFor(() => expect(screen.queryByRole("link", { name: "broken.pdf" })).toBeNull());
    expect(screen.getByRole("link", { name: "long.pdf" })).toBeVisible();
    expect(api.asked.filter(({ method }) => method === "POST")).toHaveLength(1);
    expect(await screen.findByText("Trying again: broken.pdf")).toBeInTheDocument();
  });

  it("can be tried again all at once, and says how many are left", async () => {
    const { user } = open({ failed: [lost, broken] });
    await user.click(await screen.findByRole("button", { name: "Try all again" }));
    expect(await screen.findByText("Nothing has failed")).toBeVisible();
    expect(
      await screen.findByText("Trying 2 files again. 35 more are left for another go."),
    ).toBeInTheDocument();
  });

  it("isn't offered all at once for a single file", async () => {
    open({ failed: [broken] });
    await screen.findByRole("link", { name: "broken.pdf" });
    expect(screen.queryByRole("button", { name: "Try all again" })).toBeNull();
  });

  it("stays when trying again is refused, with the reason", async () => {
    const { user } = open({ failed: [broken] });
    api.answer({
      "POST /v1/jobs/j1/retry": () =>
        problem(409, "still_processing", "This document is still being processed."),
    });
    await user.click(await screen.findByRole("button", { name: "Try again: broken.pdf" }));
    // Once to see and once to hear.
    expect(await screen.findAllByText("This document is still being processed.")).toHaveLength(2);
    expect(screen.getByRole("link", { name: "broken.pdf" })).toBeVisible();
  });

  it("is only shown to somebody who may not change anything", async () => {
    open({ failed: [lost, broken] }, { role: "viewer" });
    expect(await screen.findByRole("link", { name: "broken.pdf" })).toBeVisible();
    expect(screen.queryByRole("button", { name: /again/ })).toBeNull();
  });
});

describe("work in progress", () => {
  const reading = aJob({
    id: "j4",
    status: "running",
    first_page: 5,
    last_page: 8,
    error_message: null,
    finished_at: null,
  });

  it("comes first when nothing has failed", async () => {
    open({ running: [reading] });
    expect(await screen.findByRole("button", { name: /Running 1/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    const [row] = await rows();
    expect(row).toHaveTextContent(/march\.pdf.*Reading pages.5–8/);
  });

  it("shows what waits, and why something is tried again", async () => {
    const postponed = aJob({
      id: "j5",
      status: "queued",
      attempt: 1,
      error_message: "The service didn't answer.",
      available_at: "2126-05-20T10:00:00Z",
    });
    const { user } = open({
      running: [reading],
      queued: [aJob({ ...reading, id: "j6", status: "queued", attempt: 0 }), postponed],
    });
    await user.click(await screen.findByRole("button", { name: /Waiting 2/ }));
    expect(location.search).toBe("?show=waiting");
    await waitFor(async () => expect(await rows()).toHaveLength(2));
    const [fresh, again] = await rows();
    expect(fresh).not.toHaveTextContent(/again/);
    expect(again).toHaveTextContent("The service didn't answer.");
    expect(again).toHaveTextContent(/Next try: 20 May 2126/);
  });

  it("opens on the view that the address names", async () => {
    open({ failed: [broken], running: [reading] }, { query: "?show=running" });
    expect(await screen.findByText(/Reading pages/)).toBeVisible();
    expect(screen.queryByRole("link", { name: "broken.pdf" })).toBeNull();
  });

  it("says when nobody does the work that waits", async () => {
    open({ queued: [aJob({ status: "queued", attempt: 0 })], wait: 250 });
    expect(await screen.findByText(/has waited for 4 min 10 s/)).toBeVisible();
  });

  it("keeps the view it opened with when the numbers change", async () => {
    const { now, user } = open({ running: [reading] });
    await screen.findByRole("button", { name: /Running 1/ });
    now.failed = [broken];
    now.running = [];
    await user.click(screen.getByRole("button", { name: /Running/ }));
    expect(screen.getByRole("button", { name: /Running/ })).toHaveAttribute("aria-pressed", "true");
  });

  it("explains an empty list", async () => {
    const { user } = open();
    expect(await screen.findByText("Nothing has failed")).toBeVisible();
    await user.click(screen.getByRole("button", { name: /Running/ }));
    expect(await screen.findByText("Nothing is being worked on")).toBeVisible();
    await user.click(screen.getByRole("button", { name: /Waiting/ }));
    expect(await screen.findByText("Nothing is waiting")).toBeVisible();
  });
});
