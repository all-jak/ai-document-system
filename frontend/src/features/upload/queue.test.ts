import { describe, expect, it, vi } from "vitest";
import { Problem } from "@/lib/api/client";
import { type Send, UploadQueue } from "./queue";

const LIMITS = { extensions: [".pdf", ".xlsx"], megabytes: 1 };

function file(name: string, bytes = 10): File {
  return new File([new Uint8Array(bytes)], name);
}

/** A server that answers when the test says so. */
function slowly() {
  const waiting: { files: File[]; answer: (value: unknown) => void; fail: (e: unknown) => void }[] =
    [];
  const send: Send = (files, options) =>
    new Promise((resolve, reject) => {
      waiting.push({
        files,
        answer: (value) => resolve(value as Awaited<ReturnType<Send>>),
        fail: reject,
      });
      reports.push(options.onProgress);
    });
  const reports: ((sent: number) => void)[] = [];
  return { send, waiting, reports };
}

const accepted: Send = async (files) =>
  files.map((each) => ({
    filename: each.name,
    status: "accepted",
    document_id: `id-${each.name}`,
  }));

const settled = () => new Promise((resolve) => setTimeout(resolve));

describe("uploading", () => {
  it("sends files and remembers which document each became", async () => {
    const queue = new UploadQueue(accepted);
    queue.add([file("a.pdf"), file("b.xlsx")], LIMITS);
    await settled();
    expect(queue.items).toMatchObject([
      { name: "a.pdf", state: "done", documentId: "id-a.pdf" },
      { name: "b.xlsx", state: "done", documentId: "id-b.xlsx" },
    ]);
  });

  it("turns away what can't be read before sending anything", async () => {
    const send = vi.fn(accepted);
    const queue = new UploadQueue(send);
    queue.add([file("notes.docx"), file("huge.pdf", 1_100_000), file("empty.pdf", 0)], LIMITS);
    await settled();
    expect(send).not.toHaveBeenCalled();
    expect(queue.items.map((item) => [item.state, item.message])).toEqual([
      ["rejected", "This kind of file can't be read. Use PDF or XLSX."],
      ["rejected", "This file is larger than 1 MB."],
      ["rejected", "This file is empty."],
    ]);
  });

  it("skips the files an operating system leaves in folders", () => {
    const queue = new UploadQueue(accepted);
    queue.add([file(".DS_Store"), file("Thumbs.db"), file("~$open.xlsx"), file("a.pdf")], LIMITS);
    expect(queue.items.map((item) => item.name)).toEqual(["a.pdf"]);
  });

  it("sends small files together, at most three requests at a time", async () => {
    const { send, waiting } = slowly();
    const queue = new UploadQueue(send, { perRequest: 2, bytesPerRequest: 100, atOnce: 3 });
    queue.add(
      Array.from({ length: 9 }, (_, index) => file(`${index}.pdf`)),
      LIMITS,
    );
    expect(waiting.map((request) => request.files.length)).toEqual([2, 2, 2]);
    waiting[0]?.answer(waiting[0].files.map(() => ({ status: "accepted", document_id: "x" })));
    await settled();
    expect(waiting).toHaveLength(4);
  });

  it("sends a big file on its own", () => {
    const { send, waiting } = slowly();
    const queue = new UploadQueue(send, { perRequest: 5, bytesPerRequest: 100, atOnce: 3 });
    queue.add([file("small.pdf", 60), file("big.pdf", 500), file("other.pdf", 60)], LIMITS);
    expect(waiting.map((request) => request.files.map((each) => each.name))).toEqual([
      ["small.pdf"],
      ["big.pdf"],
      ["other.pdf"],
    ]);
  });

  it("shares the progress of a request out over its files", () => {
    const { send, reports } = slowly();
    const queue = new UploadQueue(send, { perRequest: 2, bytesPerRequest: 1000, atOnce: 1 });
    queue.add([file("a.pdf", 100), file("b.pdf", 100)], LIMITS);
    reports[0]?.(150);
    expect(queue.items.map((item) => item.progress)).toEqual([1, 0.5]);
  });

  it("offers a file that is already there again only when told to", async () => {
    const send = vi.fn<Send>(async (files, { force }) =>
      files.map(() => ({
        status: force ? "accepted" : "duplicate",
        document_id: force ? "new" : "old",
      })),
    );
    const queue = new UploadQueue(send);
    queue.add([file("a.pdf")], LIMITS);
    await settled();
    expect(queue.items[0]).toMatchObject({ state: "duplicate", documentId: "old" });
    queue.sendAgain(queue.items[0]?.key ?? "", { force: true });
    await settled();
    expect(queue.items[0]).toMatchObject({ state: "done", documentId: "new" });
  });

  it("keeps the reason a server gives for a file", async () => {
    const queue = new UploadQueue(async () => [
      { status: "rejected", error: { code: "empty", message: "This file is not a PDF." } },
    ]);
    queue.add([file("a.pdf")], LIMITS);
    await settled();
    expect(queue.items[0]).toMatchObject({
      state: "rejected",
      message: "This file is not a PDF.",
    });
  });

  it("lets a failed transfer be tried again", async () => {
    let online = false;
    const queue = new UploadQueue(async (files, options) => {
      if (!online) throw new Problem("No connection.", { status: 0, code: "offline" });
      return accepted(files, options);
    });
    queue.add([file("a.pdf")], LIMITS);
    await settled();
    expect(queue.items[0]).toMatchObject({ state: "failed", message: "No connection." });
    online = true;
    queue.sendAgain(queue.items[0]?.key ?? "");
    await settled();
    expect(queue.items[0]?.state).toBe("done");
  });

  it("waits and goes on by itself when the server asks for a slower pace", async () => {
    vi.useFakeTimers();
    let calls = 0;
    const queue = new UploadQueue(async (files, options) => {
      calls += 1;
      if (calls === 1) throw new Problem("Slow down.", { status: 429, code: "too_many_requests" });
      return accepted(files, options);
    });
    queue.add([file("a.pdf")], LIMITS);
    await vi.advanceTimersByTimeAsync(100);
    expect(queue.items[0]?.state).toBe("waiting");
    await vi.advanceTimersByTimeAsync(20_000);
    expect(queue.items[0]?.state).toBe("done");
    vi.useRealTimers();
  });

  it("waits while nobody is signed in, and goes on afterwards", async () => {
    let signedIn = false;
    const send = vi.fn<Send>(async (files, options) => {
      if (!signedIn) throw new Problem("Sign in first.", { status: 401, code: "not_signed_in" });
      return accepted(files, options);
    });
    const queue = new UploadQueue(send, { perRequest: 1, bytesPerRequest: 100, atOnce: 1 });
    queue.add([file("a.pdf"), file("b.pdf")], LIMITS);
    await settled();
    expect(queue.items.map((item) => item.state)).toEqual(["waiting", "waiting"]);
    expect(send).toHaveBeenCalledTimes(1);
    signedIn = true;
    queue.resume();
    await settled();
    expect(queue.items.map((item) => item.state)).toEqual(["done", "done"]);
  });

  it("tells listeners, with a new list each time something changed", async () => {
    const queue = new UploadQueue(accepted);
    const before = queue.items;
    const heard = vi.fn();
    queue.subscribe(heard);
    queue.add([file("a.pdf")], LIMITS);
    expect(heard).toHaveBeenCalled();
    expect(queue.items).not.toBe(before);
  });

  it("clears what is finished and keeps what is still on its way", async () => {
    const { send, waiting } = slowly();
    const queue = new UploadQueue(send, { perRequest: 1, bytesPerRequest: 100, atOnce: 3 });
    queue.add([file("a.pdf"), file("b.pdf")], LIMITS);
    waiting[0]?.answer([{ status: "accepted", document_id: "x" }]);
    await settled();
    queue.clear();
    expect(queue.items.map((item) => item.name)).toEqual(["b.pdf"]);
  });
});
