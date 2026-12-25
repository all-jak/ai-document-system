import { expect, fileRow, ROLES, sample, signedIn, signIn, test } from "./support";

for (const role of ROLES) {
  test(`${role} signs in`, async ({ page }) => {
    await page.goto("/login");
    await signIn(page, role);
    await expect(page.getByRole("heading", { name: "Inbox" })).toBeVisible();
    await page.context().storageState({ path: signedIn(role) });
  });
}

test.describe("a reviewer", () => {
  test.use({ storageState: signedIn("reviewer") });

  test("uploads files of every kind and sees them being read", async ({ page }) => {
    await page.goto("/");
    const picker = page.getByLabel("Files to upload");
    // The same invoice is in the batch and in "sent-twice", so the batch goes first.
    for (const files of [
      ["invoice-batch.pdf"],
      ["supplier-copies.pdf", "purchase-ledger.xlsx", "bookings.csv", "old-books.xls"],
      ["sent-twice.pdf", "damaged.pdf", "gst-invoice.png"],
      ["scanned-invoice.pdf", "photo-of-receipt.jpg", "scan-without-number.tiff"],
    ]) {
      if (await fileRow(page, files[0] ?? "").count()) continue; // from an earlier run
      await picker.setInputFiles(files.map(sample));
      for (const name of files) await expect(fileRow(page, name)).toBeVisible();
      await expect(fileRow(page, files[0] ?? "").getByText(/Done|Needs review/)).toBeVisible({
        timeout: 120_000,
      });
    }
    await page.getByRole("button", { name: /^Being read/ }).click();
    await expect(page.getByText("Nothing is being read")).toBeVisible({ timeout: 180_000 });
  });
});
