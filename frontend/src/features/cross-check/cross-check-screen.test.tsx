import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ComparisonDetail, Document, Role } from "@/lib/api/types";
import { fakeApi, problem } from "../../../tests/api";
import { router } from "../../../tests/navigation";
import { aComparison, aDocument } from "../../../tests/samples";
import { show } from "../../../tests/show";
import { CrossCheckScreen } from "./cross-check-screen";

vi.mock("next/navigation", () => import("../../../tests/navigation"));
vi.mock("next/link", () => import("../../../tests/link"));

const api = fakeApi();

const files = [
  aDocument({ id: "d1", filename: "ours.pdf", records: 10 }),
  aDocument({ id: "d2", filename: "theirs.pdf", records: 1 }),
  aDocument({ id: "d3", filename: "ledger.xlsx", kind: "spreadsheet", records: 40 }),
];

/** So many files of a month that the list shows only some of them. */
const month = (many: number, change: (index: number) => Partial<Document> = () => ({})) =>
  Array.from({ length: many }, (_, index) => {
    const name = `march-${String(index + 1).padStart(3, "0")}`;
    return aDocument({ id: name, filename: `${name}.pdf`, records: 1, ...change(index) });
  });

function open({
  documents = files,
  earlier = [],
  role,
  address = "/cross-check",
  most = 5000,
}: {
  documents?: Document[];
  earlier?: ComparisonDetail[];
  role?: Role;
  address?: string;
  most?: number;
} = {}) {
  history.replaceState(null, "", address);
  api.answer({
    "GET /v1/documents": ({ query }) => {
      const wanted = new URLSearchParams(query);
      const name = wanted.get("filename") ?? "";
      const named = documents.filter(({ filename }) => filename.includes(name));
      const start = named.findIndex(({ id }) => id === wanted.get("before")) + 1;
      const end = start + Number(wanted.get("limit"));
      return { items: named.slice(start, end), next: named[end] ? named[end - 1]?.id : null };
    },
    "GET /v1/documents/d1": () => ({ ...files[0], issues: [] }),
    "GET /v1/documents/d2": () => ({ ...files[1], issues: [] }),
    "GET /v1/options": () => ({ max_files_per_comparison: most }),
    "GET /v1/comparisons": ({ query }) => {
      const wanted = new URLSearchParams(query);
      const start = Number(wanted.get("offset"));
      const end = start + Number(wanted.get("limit"));
      return { items: earlier.slice(start, end), more: earlier.length > end };
    },
    "POST /v1/comparisons": () => aComparison({ id: "c9" }),
  });
  return show(<CrossCheckScreen />, role);
}

const asked = () => api.asked.filter(({ method }) => method === "POST");

describe("comparing two sets of files", () => {
  it("compares what was chosen on both sides", async () => {
    const { user } = open();
    await user.click(screen.getByRole("combobox", { name: "Check" }));
    await user.click(await screen.findByRole("option", { name: /ours\.pdf/ }));
    await user.click(screen.getByRole("option", { name: /theirs\.pdf/ }));
    await user.keyboard("{Escape}");

    await user.click(screen.getByRole("combobox", { name: "Against" }));
    expect(await screen.findByRole("option", { name: /ours\.pdf/ })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
    await user.type(screen.getByRole("combobox", { name: "Against" }), "ledger");
    await waitFor(() => expect(screen.getAllByRole("option")).toHaveLength(1));
    await user.click(screen.getByRole("option", { name: /ledger\.xlsx/ }));
    await user.keyboard("{Escape}");

    await user.click(screen.getByRole("button", { name: "Compare" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/cross-check/c9"));
    expect(asked().map(({ body }) => body)).toEqual([
      { name: "", left: ["d1", "d2"], right: ["d3"] },
    ]);
  });

  it("takes a file out again", async () => {
    const { user } = open({ address: "/cross-check?check=d1" });
    await user.click(await screen.findByRole("button", { name: "Take out ours.pdf" }));
    expect(screen.queryByText("ours.pdf")).not.toBeInTheDocument();
  });

  it("keeps what was chosen when Escape is pressed once too often", async () => {
    const { user } = open({ address: "/cross-check?check=d1" });
    await screen.findByText("ours.pdf");
    await user.click(screen.getByRole("combobox", { name: "Check" }));
    await user.keyboard("{Escape}{Escape}{Escape}");
    expect(screen.getByText("ours.pdf")).toBeVisible();
  });

  it("starts with the file that somebody came from", async () => {
    const { user } = open({ address: "/cross-check?check=d1" });
    expect(await screen.findByText("ours.pdf")).toBeVisible();
    await user.click(screen.getByRole("combobox", { name: "Against" }));
    expect(await screen.findByRole("option", { name: /ours\.pdf/ })).toHaveTextContent(
      "On the other side",
    );
  });

  it("starts with both files if somebody came from two that belong together", async () => {
    const { user } = open({ address: "/cross-check?check=d1&against=d2" });
    await screen.findByText("ours.pdf");
    await screen.findByText("theirs.pdf");
    await user.click(screen.getByRole("button", { name: "Compare" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/cross-check/c9"));
    expect(asked().map(({ body }) => body)).toEqual([{ name: "", left: ["d1"], right: ["d2"] }]);
  });

  it("can't be pressed before the files that somebody came from are there", async () => {
    const { user } = open({ address: "/cross-check?check=d1&against=d2" });
    let go = () => {};
    const gate = new Promise<void>((resolve) => {
      go = resolve;
    });
    api.answer({
      "GET /v1/documents/d2": () => gate.then(() => ({ ...files[1], issues: [] })),
    });
    await screen.findByText("ours.pdf");
    const compare = screen.getByRole("button", { name: "Compare" });
    expect(compare).toBeDisabled();

    go();
    await screen.findByText("theirs.pdf");
    await user.click(compare);
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/cross-check/c9"));
  });

  it("doesn't wait for a file that is gone, or that another one was chosen for", async () => {
    const { user } = open({ address: "/cross-check?check=gone&against=d2" });
    api.answer({ "GET /v1/documents/d2": () => new Promise(() => {}) });
    await user.click(screen.getByRole("combobox", { name: "Against" }));
    await user.click(await screen.findByRole("option", { name: /ledger\.xlsx/ }));
    await user.keyboard("{Escape}");

    await user.click(screen.getByRole("button", { name: "Compare" }));
    const check = screen.getByRole("combobox", { name: "Check" });
    expect(check).toHaveAccessibleDescription("Choose at least one file to check.");
  });

  it("says what is missing", async () => {
    const { user } = open({ address: "/cross-check?check=d1" });
    await screen.findByText("ours.pdf");
    await user.click(screen.getByRole("button", { name: "Compare" }));
    const against = screen.getByRole("combobox", { name: "Against" });
    expect(against).toHaveFocus();
    expect(against).toHaveAccessibleDescription("Choose at least one file to compare with.");
    expect(asked()).toHaveLength(0);
  });

  it("says why a file can't be compared", async () => {
    const { user } = open({
      documents: [
        aDocument({ id: "a", filename: "a.pdf", status: "processing", records: 0 }),
        aDocument({ id: "b", filename: "b.pdf", status: "failed", records: 0 }),
        aDocument({ id: "c", filename: "c.pdf", status: "completed", records: 0 }),
      ],
    });
    await user.click(screen.getByRole("combobox", { name: "Check" }));
    const options = await screen.findAllByRole("option");
    expect(options.map((option) => option.textContent)).toEqual([
      expect.stringContaining("Being read"),
      expect.stringContaining("Failed"),
      expect.stringContaining("No invoices"),
    ]);
    for (const option of options) expect(option).toHaveAttribute("aria-disabled", "true");
  });

  it("passes on why it was refused", async () => {
    const { user } = open({ address: "/cross-check?check=d1" });
    api.answer({
      "POST /v1/comparisons": () =>
        problem(409, "still_processing", "theirs.pdf is still being processed."),
    });
    await user.click(screen.getByRole("combobox", { name: "Against" }));
    await user.click(await screen.findByRole("option", { name: /theirs\.pdf/ }));
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: "Compare" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "theirs.pdf is still being processed.",
    );
    expect(router.push).not.toHaveBeenCalled();
  });
});

describe("choosing many files", () => {
  const check = () => screen.getByRole("combobox", { name: "Check" });
  const all = { name: "Choose all files with “march” in the name" };

  it("takes every file with a word in its name, however many there are", async () => {
    const { user } = open({ documents: [...files, ...month(230)] });
    await user.type(check(), "march");
    await user.click(await screen.findByRole("option", all));
    expect(await screen.findByText("230 files")).toBeVisible();
    expect(screen.getByText("march-001.pdf")).toBeVisible();
    expect(screen.getByText("and 224 more")).toBeVisible();
    expect(check()).toHaveValue("");
    for (const status of screen.getAllByRole("status")) expect(status).toBeEmptyDOMElement();

    await user.type(screen.getByRole("combobox", { name: "Against" }), "ledger");
    await user.click(await screen.findByRole("option", { name: /ledger\.xlsx/ }));
    await user.click(screen.getByRole("button", { name: "Compare" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/cross-check/c9"));
    expect(asked().map(({ body }) => body)).toEqual([
      { name: "", left: month(230).map(({ id }) => id), right: ["d3"] },
    ]);
  });

  it("leaves out what can't be compared, and says so", async () => {
    const odd: Partial<Document>[] = [
      { status: "processing", records: 0 },
      { status: "queued", records: 0 },
      { status: "failed", records: 0 },
      { records: 0 },
    ];
    const { user } = open({
      documents: [...month(10, (index) => odd[index] ?? {}), ...files],
      address: "/cross-check?against=d1",
    });
    await screen.findByText("ours.pdf");
    await user.click(check());
    await user.click(await screen.findByRole("option", { name: "Choose all files" }));
    expect(await screen.findByText("8 files")).toBeVisible();
    expect(screen.getByText(/^Left out/)).toHaveTextContent(
      "Left out: 2 files still being read, 1 failed file and 1 file without invoices.",
    );
    await user.click(screen.getByRole("button", { name: "Compare" }));
    await waitFor(() => expect(asked()).toHaveLength(1));
    expect(asked().map(({ body }) => body)).toEqual([
      {
        name: "",
        left: [...month(10).slice(4), ...files.slice(1)].map(({ id }) => id),
        right: ["d1"],
      },
    ]);
  });

  it("only offers it where there is more than one to choose", async () => {
    const { user } = open({ documents: [...files, ...month(1)] });
    await user.type(check(), "march");
    await waitFor(() => expect(screen.getAllByRole("option")).toHaveLength(1));
    expect(screen.queryByRole("option", { name: /^Choose all/ })).not.toBeInTheDocument();
  });

  it("takes none if there are more than fit", async () => {
    const { user } = open({ documents: [...files, ...month(150)], most: 120 });
    await user.type(check(), "march");
    await user.click(await screen.findByRole("option", all));
    await waitFor(() =>
      expect(check()).toHaveAccessibleDescription(
        "These are more than 120 files, which is the most for one side. Type more of the name to find fewer.",
      ),
    );
    expect(screen.queryByText("march-001.pdf")).not.toBeInTheDocument();
    expect(check()).toHaveValue("march");
  });

  it("waits with the comparison until all are there", async () => {
    const { user } = open({ documents: month(120), address: "/cross-check?against=d1" });
    await screen.findByText("ours.pdf");
    let go = () => {};
    const gate = new Promise<void>((resolve) => {
      go = resolve;
    });
    await user.type(check(), "march");
    const option = await screen.findByRole("option", all);
    api.answer({
      "GET /v1/documents": async () => {
        await gate;
        return { items: month(3), next: null };
      },
    });
    await user.click(option);
    expect(await screen.findByText("Looking for all files with “march” in the name")).toBeVisible();
    expect(screen.getByRole("button", { name: "Compare" })).toBeDisabled();
    go();
    expect(await screen.findByText("3 files")).toBeVisible();
    expect(screen.getByRole("button", { name: "Compare" })).toBeEnabled();
  });

  it("can take one of them out again, or all at once", async () => {
    const { user } = open({ documents: month(60) });
    await user.click(check());
    await user.click(await screen.findByRole("option", { name: "Choose all files" }));
    expect(await screen.findByText("60 files")).toBeVisible();
    await user.type(check(), "march-042");
    await waitFor(() => expect(screen.getAllByRole("option")).toHaveLength(1));
    await user.click(screen.getByRole("option", { name: /march-042/, selected: true }));
    expect(await screen.findByText("59 files")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Take out all" }));
    expect(screen.queryByText("march-001.pdf")).not.toBeInTheDocument();
    expect(check()).toHaveFocus();
  });
});

describe("earlier cross-checks", () => {
  it("can be followed back to the first one", async () => {
    const earlier = Array.from({ length: 51 }, (_, index) =>
      aComparison({ id: `c${index}`, name: `Check ${51 - index}` }),
    );
    const { user } = open({ earlier });
    await screen.findByRole("link", { name: "Check 51" });
    expect(screen.queryByRole("link", { name: "Check 1" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show more cross-checks" }));
    expect(await screen.findByRole("link", { name: "Check 1" })).toBeVisible();
    expect(screen.queryByRole("button", { name: /^Show more/ })).not.toBeInTheDocument();
  });

  const summary = { ...aComparison().summary, matched: 9 };

  it("are listed with what came out", async () => {
    open({
      earlier: [
        aComparison({
          id: "c1",
          name: "ours.pdf against theirs.pdf",
          summary: { ...summary, mismatched: 3, left_only: 1, right_only: 1 },
        }),
        aComparison({ id: "c2", name: "March", summary }),
      ],
    });
    const link = await screen.findByRole("link", { name: "ours.pdf against theirs.pdf" });
    expect(link).toHaveAttribute("href", "/cross-check/c1");
    const [, first, second] = screen.getAllByRole("row");
    expect(first).toHaveTextContent("3 differ, 2 only on one side, 9 equal");
    expect(second).toHaveTextContent("All 9 equal");
  });

  it("explain themselves when there are none", async () => {
    open();
    expect(await screen.findByRole("heading", { name: "No cross-check yet" })).toBeVisible();
  });

  it("are all that somebody sees who may only look", async () => {
    open({ role: "viewer", earlier: [aComparison({ id: "c1" })] });
    expect(await screen.findByRole("link", { name: /against/ })).toBeVisible();
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
  });
});
