import { expect, signedIn, test } from "./support";

test.use({ storageState: signedIn("reviewer") });

test("a failed file is tried again, and fails again for the same reason", async ({ page }) => {
  await page.goto("/activity");
  const row = page.getByRole("row").filter({ hasText: "damaged.pdf" });
  await expect(row).toContainText("The PDF is damaged and can't be opened.");
  await row.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("Trying again: damaged.pdf")).toBeVisible();
  await expect(row).toContainText("The PDF is damaged and can't be opened.", { timeout: 60_000 });
});
