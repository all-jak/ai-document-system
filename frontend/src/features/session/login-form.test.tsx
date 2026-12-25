import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { fakeApi, problem } from "../../../tests/api";
import { router } from "../../../tests/navigation";
import { show } from "../../../tests/show";
import { LoginForm } from "./login-form";

vi.mock("next/navigation", () => import("../../../tests/navigation"));

const api = fakeApi();

async function signIn(user: ReturnType<typeof show>["user"], password: string) {
  await user.type(screen.getByLabelText("Email"), "robin@example.com");
  await user.type(screen.getByLabelText("Password"), password);
  await user.click(screen.getByRole("button", { name: "Sign in" }));
}

describe("signing in", () => {
  it("leads to the page that was asked for", async () => {
    api.answer({ "POST /v1/auth/login": () => ({ id: "u", name: "Robin", role: "reviewer" }) });
    const { user } = show(<LoginForm next="/review/7" />);
    await signIn(user, "right-password");
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/review/7"));
    expect(api.asked).toMatchObject([
      { body: { email: "robin@example.com", password: "right-password" } },
    ]);
  });

  it("says why it didn't work, and keeps what was typed", async () => {
    api.answer({
      "POST /v1/auth/login": () =>
        problem(401, "wrong_login", "The email address or the password is wrong."),
    });
    const { user } = show(<LoginForm next="/" />);
    await signIn(user, "wrong-password");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The email address or the password is wrong.",
    );
    expect(router.replace).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Email")).toHaveValue("robin@example.com");
    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled();
  });

  it("needs both boxes filled in", async () => {
    const { user } = show(<LoginForm next="/" />);
    await user.type(screen.getByLabelText("Email"), "robin@example.com");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(api.asked).toEqual([]);
  });

  it("never puts the password into the address, even before the page is ready", () => {
    show(<LoginForm next="/" />);
    expect(screen.getByLabelText("Password").closest("form")).toHaveAttribute("method", "post");
  });
});
