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

function open({
  documents = files,
  earlier = [],
  role,
  address = "/cross-check",
}: {
  documents?: Document[];
  earlier?: ComparisonDetail[];
  role?: Role;
  address?: string;
} = {}) {
  history.replaceState(null, "", address);
  api.answer({
    "GET /v1/documents": ({ query }) => {
      const name = new URLSearchParams(query).get("filename") ?? "";
      return { items: documents.filter(({ filename }) => filename.includes(name)), next: null };
    },
    "GET /v1/documents/d1": () => ({ ...files[0], issues: [] }),
    "GET /v1/documents/d2": () => ({ ...files[1], issues: [] }),
    "GET /v1/comparisons": () => earlier,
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

describe("earlier cross-checks", () => {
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
