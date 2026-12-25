import { expect, fileRow, sample, signedIn, test } from "./support";

test.describe("somebody who reviews", () => {
  test.use({ storageState: signedIn("reviewer") });

  test("sees what is in each file", async ({ page }) => {
    await page.goto("/");
    await expect(fileRow(page, "invoice-batch.pdf")).toContainText("12 invoices");
    await expect(fileRow(page, "purchase-ledger.xlsx")).toContainText("12 invoices");
    await expect(fileRow(page, "damaged.pdf")).toContainText(
      "The PDF is damaged and can't be opened.",
    );
  });

  test("uploads one more file and gets its result without reloading", async ({ page }) => {
    await page.goto("/");
    await page.getByLabel("Files to upload").setInputFiles(sample("rechnung.pdf"));
    const row = fileRow(page, "rechnung.pdf");
    await expect(row).toContainText("Done", { timeout: 60_000 });
    await expect(row).toContainText("1,938.71 EUR");
  });

  test("is told that a file is already there", async ({ page }) => {
    await page.goto("/");
    await page.getByLabel("Files to upload").setInputFiles(sample("invoice-batch.pdf"));
    const uploads = page.getByRole("region", { name: "Uploads" });
    await uploads.getByRole("link", { name: "Open it" }).click();
    await expect(page.getByRole("heading", { name: "invoice-batch.pdf" })).toBeVisible();
  });
});

test.describe("somebody who only looks things up", () => {
  test.use({ storageState: signedIn("viewer") });

  test("can open files but not add any", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("button", { name: "Upload" })).toHaveCount(0);
    await page.getByRole("link", { name: "purchase-ledger.xlsx" }).click();
    await expect(page.getByRole("heading", { name: "purchase-ledger.xlsx" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Delete" })).toHaveCount(0);
  });
});
