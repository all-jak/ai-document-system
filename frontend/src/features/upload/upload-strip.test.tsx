import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { createRef } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Role } from "@/lib/api/types";
import { fakeApi } from "../../../tests/api";
import { router } from "../../../tests/navigation";
import { Sending } from "../../../tests/sending";
import { show } from "../../../tests/show";
import { DropArea } from "./drop-area";
import { UploadStrip } from "./upload-strip";
import { UploadProvider } from "./uploads";

vi.mock("next/navigation", () => import("../../../tests/navigation"));
vi.mock("next/link", () => import("../../../tests/link"));

const api = fakeApi();

afterEach(() => vi.useRealTimers());

const file = (name: string, size = 100) => new File(["x".repeat(size)], name);

function open(role: Role = "reviewer") {
  api.answer({
    "GET /v1/options": () => ({
      max_upload_mb: 250,
      max_files_per_upload: 100,
      extensions: [".pdf", ".xlsx"],
      currencies: ["EUR"],
    }),
  });
  const picker = createRef<HTMLInputElement>();
  return show(
    <UploadProvider>
      <DropArea>
        <UploadStrip picker={picker} />
      </DropArea>
    </UploadProvider>,
    role,
  );
}

async function choose(user: ReturnType<typeof show>["user"], ...files: File[]) {
  await user.upload(await screen.findByLabelText("Files to upload"), files);
}

async function sending(number = 1): Promise<Sending> {
  await waitFor(() => expect(Sending.all).toHaveLength(number));
  return Sending.all[number - 1] as Sending;
}

describe("the upload strip", () => {
  it("says which files are taken, and how big they may be", async () => {
    open();
    expect(await screen.findByText("PDF and XLSX, up to 250 MB each.")).toBeVisible();
  });

  it("shows how far the files have come, and leaves when all have arrived", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { user } = open();
    await choose(user, file("march.pdf"), file("april.pdf"));
    const request = await sending();
    expect(request.files).toEqual(["march.pdf", "april.pdf"]);
    request.comesTo(50);
    expect(screen.getByRole("status")).toHaveTextContent("0 of 2 files uploaded");
    expect(screen.getByRole("progressbar", { name: "Uploaded" })).toHaveAttribute(
      "aria-valuenow",
      "25",
    );
    request.answer(202, [
      { status: "accepted", document_id: "d1" },
      { status: "accepted", document_id: "d2" },
    ]);
    expect(await screen.findByText("2 files uploaded")).toBeVisible();
    act(() => vi.advanceTimersByTime(4_000));
    expect(await screen.findByText(/Drop files anywhere/)).toBeVisible();
  });

  it("leads to the copy that is already there, or uploads the file anyway", async () => {
    const { user } = open();
    await choose(user, file("march.pdf"));
    const first = await sending();
    first.answer(200, [
      {
        status: "duplicate",
        document_id: "d1",
        error: { code: "duplicate", message: "This file is already here." },
      },
    ]);
    expect(await screen.findByText("This file is already here.")).toBeVisible();
    expect(await screen.findByRole("link", { name: "Open it" })).toHaveAttribute(
      "href",
      "/documents/d1",
    );
    await user.click(screen.getByRole("button", { name: "Upload anyway" }));
    const second = await sending(2);
    expect(first.address).toContain("force=false");
    expect(second.address).toContain("force=true");
  });

  it("names the file that can't be read, and sends the others", async () => {
    open();
    // The picker itself only offers what can be read, but a folder can hold anything.
    const files = [file("notes.docx"), file("march.pdf")];
    fireEvent.change(screen.getByLabelText("a folder"), { target: { files } });
    expect((await sending()).files).toEqual(["march.pdf"]);
    expect(screen.getByText("notes.docx").closest("li")).toHaveTextContent(
      "This kind of file can't be read. Use PDF or XLSX.",
    );
  });

  it("sends a file again after the connection broke", async () => {
    const { user } = open();
    await choose(user, file("march.pdf"));
    (await sending()).breaksOff();
    await user.click(await screen.findByRole("button", { name: "Try again" }));
    expect((await sending(2)).files).toEqual(["march.pdf"]);
  });
});

describe("dropping files", () => {
  const files = [file("march.pdf")];
  const carrying = { dataTransfer: { types: ["Files"], files, items: [] } };

  it("works anywhere in the window, and shows the inbox", async () => {
    history.replaceState(null, "", "/search");
    open();
    fireEvent.dragEnter(window, carrying);
    expect(screen.getByText("Let go to upload")).toBeVisible();
    fireEvent.drop(window, carrying);
    expect((await sending()).files).toEqual(["march.pdf"]);
    expect(router.push).toHaveBeenCalledWith("/");
    expect(screen.queryByText("Let go to upload")).not.toBeInTheDocument();
  });

  it("isn't offered for text, or to somebody who may only look", () => {
    const { unmount } = open();
    fireEvent.dragEnter(window, { dataTransfer: { types: ["text/plain"], files: [], items: [] } });
    expect(screen.queryByText("Let go to upload")).not.toBeInTheDocument();
    unmount();
    open("viewer");
    fireEvent.dragEnter(window, carrying);
    expect(screen.queryByText("Let go to upload")).not.toBeInTheDocument();
  });
});
