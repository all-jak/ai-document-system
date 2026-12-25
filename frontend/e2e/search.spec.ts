import { readFile } from "node:fs/promises";
import { expect, signedIn, test } from "./support";

test.use({ storageState: signedIn("viewer") });

test("invoices are found by number, amount, word and meaning", async ({ page }) => {
  await page.goto("/search");
  const box = page.getByRole("searchbox", { name: "Search" });
  const results = page.getByRole("list", { name: "Results" }).getByRole("listitem");

  await box.fill("INV-70374");
  await expect(results.first()).toContainText("Henry PLC");
  await box.fill("10,762.62");
  await expect(results.first()).toContainText("INV-70374");
  await box.fill("safety gloves");
  await expect(results.first().locator("mark").first()).toBeVisible();
  await box.fill("something to protect my hands");
  await expect(results.first()).toContainText(/gloves/i);
  await expect(page).toHaveURL(/q=something\+to\+protect/);
});

test("filters narrow the list and the download", async ({ page }) => {
  await page.goto("/search");
  await page.getByLabel("Currency").selectOption("INR");
  const results = page.getByRole("list", { name: "Results" }).getByRole("listitem");
  await expect(results.first()).toContainText("INR");
  await expect(results.filter({ hasNotText: "INR" })).toHaveCount(0);

  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: /Download/ }).click();
  const lines = (await readFile(await (await download).path(), "utf8")).trim().split("\n");
  expect(lines[0]).toContain("Invoice number");
  expect(lines).toHaveLength((await results.count()) + 1);
});
