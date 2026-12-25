import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent, { type UserEvent } from "@testing-library/user-event";
import { type ReactNode, useRef } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Me } from "@/lib/api/types";
import { queryClient } from "@/lib/query-client";
import { problem } from "../../../tests/api";
import { asksBeforeClosing, browser } from "../../../tests/browser";
import { api, box, button, clean, flagged, later, serve } from "../../../tests/desk";
import { router } from "../../../tests/navigation";
import { aField } from "../../../tests/samples";
import { Sending } from "../../../tests/sending";
import { aMoment } from "../../../tests/show";
import { ReviewScreen } from "../review/review-screen";
import { UploadStrip } from "../upload/upload-strip";
import { App } from "./app";

vi.mock("next/navigation", () => import("../../../tests/navigation"));
vi.mock("next/link", () => import("../../../tests/link"));

const robin: Me = { name: "Robin", email: "robin@example.com", role: "reviewer" };
const kim: Me = { name: "Kim", email: "kim@example.com", role: "reviewer" };

/** A live connection on which nothing happens. */
class Quiet {
  addEventListener() {}
  close() {}
}

beforeEach(() => {
  vi.stubGlobal("EventSource", Quiet);
  api.answer({
    "GET /v1/stats": () => ({ records: { needs_review: 3 } }),
    "GET /v1/options": () => ({
      max_upload_mb: 250,
      max_files_per_upload: 100,
      extensions: [".pdf"],
      currencies: ["EUR"],
    }),
    "POST /v1/auth/logout": () => new Response(null, { status: 204 }),
  });
});
afterEach(() => queryClient().clear());

const signedOut = () => problem(401, "not_signed_in", "Sign in first.");
const asked = (what: string) => api.asked.filter((one) => `${one.method} ${one.path}` === what);

function start(page: ReactNode) {
  const view = render(<App me={robin}>{page}</App>);
  return {
    user: userEvent.setup(),
    /** Follows a link to another page of the app. */
    goTo: (path: string, next: ReactNode, me = robin) => {
      act(() => history.pushState(null, "", path));
      view.rerender(<App me={me}>{next}</App>);
    },
    leave: () => view.unmount(),
  };
}

/** Changes the total of an invoice and doesn't save it. */
async function typeInto(record: { id: string }, text = "1200") {
  history.replaceState(null, "", `/review/${record.id}`);
  const view = start(<ReviewScreen id={record.id} />);
  const total = await box("Total");
  await view.user.clear(total);
  await view.user.type(total, text);
  await view.user.tab();
  return { ...view, total };
}

function Inbox() {
  const picker = useRef<HTMLInputElement>(null);
  return <UploadStrip picker={picker} />;
}

async function upload(user: UserEvent, ...names: string[]) {
  const files = names.map((name) => new File(["x"], name));
  await user.upload(await screen.findByLabelText("Files to upload"), files);
  await waitFor(() => expect(Sending.all).toHaveLength(1));
}

const wayBack = () => screen.queryByRole("link", { name: /^Unsaved/ });
const signOut = () => screen.getAllByRole("button", { name: "Sign out" })[0] as HTMLElement;
const question = () => screen.findByRole("alertdialog");

describe("changes that aren't saved", () => {
  it("can be found again from every other page", async () => {
    const { record } = serve(flagged);
    const view = await typeInto(record);
    expect(wayBack()).toBeNull();

    view.goTo("/search", <p>Search</p>);
    expect(wayBack()).toHaveAccessibleName("Unsaved: changes to INV-7");
    expect(wayBack()).toHaveAttribute("href", `/review/${record.id}`);

    view.goTo(`/review/${record.id}`, <ReviewScreen id={record.id} />);
    expect(await box("Total")).toHaveValue("1,200.00");
    expect(wayBack()).toBeNull();
  });

  it("are pointed out when their page is left", async () => {
    const { record } = serve(flagged);
    const view = await typeInto(record);
    expect(screen.queryByText(/aren’t saved/)).toBeNull();
    view.goTo("/search", <p>Search</p>);
    expect(await screen.findByText("Your changes to INV-7 aren’t saved yet.")).toBeVisible();
    await view.user.click(button("Go back to them"));
    expect(router.push).toHaveBeenCalledWith(`/review/${record.id}`);
  });

  it("lead to the invoice that was changed last, if there are several", async () => {
    const first = serve(flagged).record;
    const number = aField("INV-8");
    const second = serve({
      ...flagged,
      invoice_number: "INV-8",
      fields: { ...flagged.fields, invoice_number: number },
    }).record;
    const view = await typeInto(first);
    view.goTo(`/review/${second.id}`, <ReviewScreen id={second.id} />);
    await view.user.type(await box("Total"), "9");
    view.goTo("/", <p>Inbox</p>);
    expect(wayBack()).toHaveAccessibleName("Unsaved: changes to 2 invoices, last to INV-8");
    expect(wayBack()).toHaveAttribute("href", `/review/${second.id}`);
  });

  it("are never saved by somebody else who signs in after them", async () => {
    const { record } = serve(flagged);
    const view = await typeInto(record);
    view.goTo("/", <p>Inbox</p>, kim);
    expect(wayBack()).toBeNull();
    view.goTo(`/review/${record.id}`, <ReviewScreen id={record.id} />, kim);
    expect(await box("Total")).toHaveValue("1,300.00");
    expect(asksBeforeClosing()).toBe(false);
  });
});

describe("signing out", () => {
  it("happens at once if nothing is lost by it", async () => {
    const { user } = start(<p>Inbox</p>);
    await user.click(signOut());
    await waitFor(() => expect(browser.assign).toHaveBeenCalledWith("/login"));
    expect(asked("POST /v1/auth/logout")).toHaveLength(1);
  });

  it("asks first while something isn't saved", async () => {
    const { record } = serve(flagged);
    const { user, total } = await typeInto(record);
    await user.click(signOut());
    expect(await question()).toHaveTextContent(
      "Your changes to INV-7 aren’t saved and would be lost.",
    );
    await user.click(button("Cancel"));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(asked("POST /v1/auth/logout")).toEqual([]);
    expect(total).toHaveValue("1,200.00");

    await user.click(signOut());
    await user.click(within(await question()).getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(browser.assign).toHaveBeenCalledWith("/login"));
    expect(asksBeforeClosing()).toBe(false);
  });

  it("asks first while files are on their way", async () => {
    const { user } = start(<Inbox />);
    await upload(user, "a.pdf", "b.pdf");
    await user.click(signOut());
    expect(await question()).toHaveTextContent("2 files haven’t been uploaded yet");
    expect(asksBeforeClosing()).toBe(true);
    await user.click(within(await question()).getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(browser.assign).toHaveBeenCalledWith("/login"));
    expect(asksBeforeClosing()).toBe(false);
  });

  it("is said not to have worked if it didn't, and loses nothing then", async () => {
    api.answer({ "POST /v1/auth/logout": () => problem(503, "busy", "The server is busy.") });
    const { record } = serve(flagged);
    const { user, total } = await typeInto(record);
    await user.click(signOut());
    await user.click(within(await question()).getByRole("button", { name: "Sign out" }));
    expect(
      (await screen.findAllByText("You are still signed in. The server is busy."))[0],
    ).toBeInTheDocument();
    expect(browser.assign).not.toHaveBeenCalled();
    expect(total).toHaveValue("1,200.00");
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  });

  it("just leaves if the session had ended already", async () => {
    api.answer({ "POST /v1/auth/logout": signedOut });
    const { user } = start(<p>Inbox</p>);
    await user.click(signOut());
    await waitFor(() => expect(browser.assign).toHaveBeenCalledWith("/login"));
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("can't be undone with the browser's way back", async () => {
    const { user } = start(<p>Inbox</p>);
    await user.click(signOut());
    await waitFor(() => expect(browser.assign).toHaveBeenCalled());
    window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
    expect(browser.reload).toHaveBeenCalled();
  });
});

describe("a session that ends", () => {
  /** Saves with a session that has just ended. */
  async function saveTooLate() {
    const served = serve(flagged);
    const view = await typeInto(served.record);
    api.answer({
      [`PATCH ${served.path}`]: signedOut,
      "GET /v1/auth/me": signedOut,
      "POST /v1/auth/login": () => robin,
    });
    await view.user.click(button("Save"));
    const layer = await question();
    return { ...served, ...view, layer };
  }

  it("is renewed in place, and nothing that was typed is lost", async () => {
    const { user, layer, record, path, total } = await saveTooLate();
    expect(layer).toHaveAccessibleName("Sign in again");
    expect(browser.assign).not.toHaveBeenCalled();
    expect(within(layer).getByLabelText("Email")).toHaveValue("robin@example.com");
    expect(within(layer).getByLabelText("Email")).toHaveAttribute("readonly");
    await waitFor(() => expect(within(layer).getByLabelText("Password")).toHaveFocus());

    const before = asked(`GET ${path}`).length;
    await user.keyboard("secret{Enter}");
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(asked("POST /v1/auth/login")[0]?.body).toEqual({
      email: "robin@example.com",
      password: "secret",
    });
    // What the page shows may be hours old by now, and so may be what this person may do.
    await waitFor(() => expect(asked(`GET ${path}`).length).toBeGreaterThan(before));
    expect(router.refresh).toHaveBeenCalled();

    expect(total).toHaveValue("1,200.00");
    api.answer({ [`PATCH ${path}`]: () => ({ ...clean, id: record.id, version: 2 }) });
    await user.click(button("Save"));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Save" })).toBeNull());
  });

  it("stays ended with the wrong password", async () => {
    const { user, layer } = await saveTooLate();
    api.answer({
      "POST /v1/auth/login": () =>
        problem(401, "invalid_credentials", "The email address or the password is wrong."),
    });
    await user.type(within(layer).getByLabelText("Password"), "secret{Enter}");
    expect(await within(layer).findByRole("alert")).toHaveTextContent("the password is wrong");
    expect(layer).toBeVisible();
  });

  it("can't be waved away", async () => {
    const { user, layer } = await saveTooLate();
    await user.keyboard("{Escape}");
    await aMoment();
    expect(layer).toBeVisible();
    await user.click(within(layer).getByRole("button", { name: "Use another account" }));
    expect(browser.assign).toHaveBeenCalledWith("/login");
  });

  it("goes on once the same person has signed in again in another tab", async () => {
    const { layer } = await saveTooLate();
    api.answer({ "GET /v1/auth/me": () => kim });
    window.dispatchEvent(new Event("focus"));
    await waitFor(() => expect(asked("GET /v1/auth/me").length).toBeGreaterThan(1));
    expect(layer).toBeVisible();
    api.answer({ "GET /v1/auth/me": () => robin });
    window.dispatchEvent(new Event("focus"));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  });

  it("doesn't lose files that were on their way", async () => {
    api.answer({ "GET /v1/auth/me": signedOut, "POST /v1/auth/login": () => robin });
    const { user } = start(<Inbox />);
    await upload(user, "a.pdf");
    Sending.all[0]?.answer(401, []);
    await user.type(within(await question()).getByLabelText("Password"), "secret{Enter}");
    await waitFor(() => expect(Sending.all).toHaveLength(2));
    Sending.all[1]?.answer(200, [{ status: "accepted", document_id: "d1" }]);
    expect(await screen.findByText("1 file uploaded")).toBeVisible();
  });

  it("isn't ended by an answer that comes too late", async () => {
    const { record, path } = serve(flagged);
    const { user } = await typeInto(record);
    const late = later();
    api.answer({ [`PATCH ${path}`]: () => late.answer, "GET /v1/auth/me": () => robin });
    await user.click(button("Save"));
    late.give(signedOut());
    await waitFor(() => expect(asked("GET /v1/auth/me")).toHaveLength(1));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  });
});
