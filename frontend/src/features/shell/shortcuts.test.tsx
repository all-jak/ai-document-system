import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { router } from "../../../tests/navigation";
import { Shortcuts } from "./shortcuts";

vi.mock("next/navigation", () => import("../../../tests/navigation"));

function Page() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <input aria-label="Notes" />
      <button type="button" onClick={() => setOpen(true)}>
        Keyboard shortcuts
      </button>
      <Shortcuts open={open} onOpen={setOpen} />
    </>
  );
}

function open() {
  const user = userEvent.setup();
  return { user, ...render(<Page />) };
}

const list = () => screen.queryByRole("dialog", { name: "Keyboard shortcuts" });
const choice = () => screen.findByRole("checkbox", { name: "Use the shortcuts with a single key" });

beforeEach(() => {
  localStorage.clear();
  act(() => window.dispatchEvent(new StorageEvent("storage")));
});

describe("shortcuts with a single key", () => {
  it("do something, unless they are typed into a box", async () => {
    const { user } = open();
    await user.type(screen.getByRole("textbox", { name: "Notes" }), "?/");
    expect(screen.getByRole("textbox", { name: "Notes" })).toHaveValue("?/");
    expect(router.push).not.toHaveBeenCalled();
    expect(list()).toBeNull();
    await user.click(document.body);
    await user.keyboard("/");
    expect(router.push).toHaveBeenCalledWith("/search");
    await user.keyboard("?");
    expect(list()).toBeVisible();
  });

  it("can be turned off, also for the next time", async () => {
    const { user, unmount } = open();
    await user.click(screen.getByRole("button", { name: "Keyboard shortcuts" }));
    expect(await choice()).toBeChecked();
    await user.click(await choice());
    await user.keyboard("{Escape}");
    await user.keyboard("?/");
    expect(list()).toBeNull();
    expect(router.push).not.toHaveBeenCalled();
    unmount();

    act(() => window.dispatchEvent(new StorageEvent("storage")));
    const again = open();
    await again.user.keyboard("?");
    expect(list()).toBeNull();
    await again.user.click(screen.getByRole("button", { name: "Keyboard shortcuts" }));
    expect(await choice()).not.toBeChecked();
    await again.user.click(await choice());
    await again.user.keyboard("{Escape}");
    await again.user.keyboard("/");
    expect(router.push).toHaveBeenCalledWith("/search");
  });
});
