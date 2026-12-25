import { expect, signIn, test } from "./support";

test("the right password leads to the page that was asked for", async ({ page }) => {
  await page.goto("/search?q=toner");
  await expect(page).toHaveURL(/\/login\?next=/);
  await signIn(page, "reviewer", "not the password");
  await expect(page.getByText(/^The email address or the password/)).toBeVisible();
  await signIn(page, "reviewer");
  await expect(page).toHaveURL(/\/search\?q=toner$/);
});

test("nothing is left open after signing out", async ({ page }) => {
  await page.goto("/login");
  await signIn(page, "viewer");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/activity");
  await expect(page).toHaveURL(/\/login\?next=%2Factivity$/);
});

test("pages only run their own scripts", async ({ page }) => {
  const answer = await page.goto("/login");
  const policy = answer?.headers()["content-security-policy"] ?? "";
  expect(policy).toMatch(/script-src [^;]*'nonce-[^']+'/);
  expect(policy).not.toMatch(/script-src [^;]*'unsafe-inline'/);
  expect(policy).toContain("frame-ancestors 'none'");
});
