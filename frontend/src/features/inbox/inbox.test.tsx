import { screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { UploadProvider } from "@/features/upload/uploads";
import type { Document, Role } from "@/lib/api/types";
import { fakeApi, problem } from "../../../tests/api";
import { aDocument, aRow } from "../../../tests/samples";
import { show } from "../../../tests/show";
import { Inbox } from "./inbox";

vi.mock("next/navigation", () => import("../../../tests/navigation"));
vi.mock("next/link", () => import("../../../tests/link"));

const server = vi.hoisted(() => ({ take: vi.fn() }));
vi.mock("@/features/upload/send", () => ({ sendFiles: server.take }));

const api = fakeApi();
let stored: Document[] = [];

beforeEach(() => {
  server.take.mockReset().mockImplementation(async (files: File[]) => {
    stored = [
      ...files.map(({ name }) => aDocument({ id: name, filename: name, status: "queued" })),
      ...stored,
    ];
    return files.map(({ name }) => ({ status: "accepted", document_id: name, error: null }));
  });
});

function open(documents: Document[], role: Role = "reviewer") {
  stored = documents;
  api.answer({
    "GET /v1/documents": () => ({ items: stored, next: null }),
    "GET /v1/stats": () => ({
      documents: { needs_review: 1, failed: 1 },
      records: { needs_review: 3 },
      last_day: { documents: 2, failed: 1, pages: 4, median_seconds: 3 },
    }),
    "GET /v1/options": () => ({
      max_upload_mb: 250,
      max_files_per_upload: 100,
      extensions: [".pdf", ".xlsx"],
      currencies: ["EUR"],
    }),
  });
  return show(
    <UploadProvider>
      <Inbox />
    </UploadProvider>,
    role,
  );
}

describe("the inbox", () => {
  it("says what is in each file, and leads there", async () => {
    open([
      aDocument({ id: "d1", filename: "march.pdf", first_record: aRow({ id: "r1" }) }),
      aDocument({ id: "d2", filename: "batch.pdf", records: 12, waiting: 2 }),
      aDocument({
        id: "d3",
        filename: "broken.pdf",
        status: "failed",
        records: 0,
        error_message: "The PDF is damaged.",
      }),
    ]);
    expect(await screen.findByRole("link", { name: "march.pdf" })).toHaveAttribute(
      "href",
      "/documents/d1",
    );
    expect(screen.getByRole("link", { name: "Acme Ltd, INV-7" })).toHaveAttribute(
      "href",
      "/review/r1",
    );
    expect(screen.getByRole("link", { name: "12 invoices, 2 to review" })).toBeVisible();
    expect(screen.getByText("The PDF is damaged.")).toBeVisible();
  });

  it("doesn't pass over pages that couldn't be read", async () => {
    open([aDocument({ id: "d1", filename: "torn.pdf", records: 3, pages_failed: 8 })]);
    expect(await screen.findByRole("link", { name: "3 invoices" })).toBeVisible();
    expect(screen.getByRole("link", { name: "8 pages couldn’t be read" })).toHaveAttribute(
      "href",
      "/documents/d1?view=pages",
    );
  });

  it("counts invoices on the button and files in the list, and says which is which", async () => {
    open([aDocument()]);
    expect(await screen.findByRole("link", { name: "Review 3 invoices" })).toHaveAttribute(
      "href",
      "/review",
    );
  });

  it("counts pages, which a workbook doesn't have", async () => {
    open([
      aDocument({ id: "d1", filename: "march.pdf", page_count: 48 }),
      aDocument({ id: "d2", filename: "ledger.xlsx", kind: "spreadsheet", page_count: 11 }),
    ]);
    expect(await screen.findByRole("cell", { name: "48" })).toBeVisible();
    expect(screen.queryByRole("cell", { name: "11" })).toBeNull();
  });

  it("can be narrowed to the files that have failed", async () => {
    const { user } = open([aDocument()]);
    await user.click(await screen.findByRole("button", { name: /Failed/ }));
    await waitFor(() => expect(api.asked.at(-1)?.query).toContain("status=failed"));
    expect(location.search).toBe("?show=failed");
  });

  it("lists a new file as soon as it was sent", async () => {
    const { user } = open([]);
    expect(await screen.findByText("No files yet")).toBeVisible();
    await user.upload(
      screen.getByLabelText("Files to upload"),
      new File(["%PDF"], "april.pdf", { type: "application/pdf" }),
    );
    expect(await screen.findByRole("link", { name: "april.pdf" })).toBeVisible();
    expect(screen.getByRole("status")).toHaveTextContent("1 file uploaded");
  });

  it("offers no upload to somebody who may only look", async () => {
    open([], "viewer");
    expect(await screen.findByText("No files yet")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Upload" })).toBeNull();
    expect(screen.queryByLabelText("Files to upload")).toBeNull();
  });

  it("explains when the list can't be had, and tries again", async () => {
    const { user } = open([aDocument()]);
    let broken = true;
    api.answer({
      "GET /v1/documents": () =>
        broken
          ? problem(503, "unavailable", "The database can't be reached.")
          : { items: stored, next: null },
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("The database can't be reached.");
    broken = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("link", { name: "march.pdf" })).toBeVisible();
  });
});
