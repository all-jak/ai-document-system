import { barriers, expect, noHurry, signedIn, test } from "./support";

test.use({ storageState: signedIn("reviewer") });

/** The ledger was made from the batch, with one total, one number and two entries changed. */
test("a PDF is compared with a workbook, down to the originals", async ({ page }) => {
  await page.goto("/cross-check");
  for (const [side, file] of [
    ["Check", "invoice-batch.pdf"],
    ["Against", "purchase-ledger.xlsx"],
  ] as const) {
    await page.getByRole("combobox", { name: side }).fill(file);
    await page.getByRole("option", { name: file }).click();
    await page.keyboard.press("Escape");
  }
  await page.getByRole("button", { name: "Compare" }).click();
  await expect(
    page.getByRole("heading", { name: "invoice-batch.pdf against purchase-ledger.xlsx" }),
  ).toBeVisible();
  await expect(page.getByText("+90.00").first()).toBeVisible();

  const invoices = page.getByRole("table", { name: "Invoices side by side" });
  const changed = invoices.getByRole("rowgroup").filter({ hasText: "+90.00" });
  await changed.getByRole("link").click();
  await expect(page).toHaveURL(/\/pair\?/);
  await expect(page.getByRole("img", { name: /^Page/ })).toBeVisible();
  const ledger = page.getByRole("table", { name: "Purchase ledger" });
  await expect(ledger.getByRole("cell", { name: "44630.27" })).toBeInViewport();
  // However far to the right the amount is, its row can be told.
  await expect(ledger.getByRole("rowheader", { name: "6", exact: true })).toBeInViewport();
});

test("all files with a word in their name are chosen at once, by keyboard", async ({ page }) => {
  await page.goto("/cross-check");
  await page.getByRole("combobox", { name: "Check" }).fill("invoice");
  const all = page.getByRole("option", { name: "Choose all files with “invoice” in the name" });
  await expect(all).toBeVisible();
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("Enter");
  for (const file of ["invoice-batch.pdf", "scanned-invoice.pdf", "gst-invoice.png"]) {
    await expect(page.getByRole("button", { name: `Take out ${file}` })).toBeVisible();
  }
});

test("two PDFs are compared", async ({ page }) => {
  await page.goto("/cross-check");
  for (const [side, file] of [
    ["Check", "supplier-copies.pdf"],
    ["Against", "invoice-batch.pdf"],
  ] as const) {
    await page.getByRole("combobox", { name: side }).fill(file);
    await page.getByRole("option", { name: file }).click();
    await page.keyboard.press("Escape");
  }
  await page.getByRole("button", { name: "Compare" }).click();
  await expect(page.getByText("+12.50").first()).toBeVisible();
  await expect(page.getByRole("button", { name: /^Only in invoice-batch.pdf/ })).toContainText("1");
});

test("a file whose invoices came before leads to a cross-check, or is set aside", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("link", { name: "supplier-copies.pdf" }).click();
  const problems = page.getByRole("list", { name: "Problems with this file" });
  const reason = "All 11 invoices were already received in invoice-batch.pdf.";
  await expect(problems).toContainText(reason);
  const address = page.url();
  await noHurry(page);
  await problems.getByRole("link", { name: "Cross-check both" }).click();
  await page.getByRole("button", { name: "Compare" }).click();
  await expect(
    page.getByRole("heading", { name: "invoice-batch.pdf against supplier-copies.pdf" }),
  ).toBeVisible();

  await page.goto(address);
  await expect(problems).toContainText(reason);
  await noHurry(page);
  await problems.getByRole("button", { name: "Set aside all 11" }).click();
  const back = problems.getByRole("button", { name: "Reopen all 11" });
  await expect(back).toBeFocused();
  await expect(page.getByText("Done", { exact: true })).toBeVisible();
  expect(await barriers(page)).toEqual([]);
  await noHurry(page);
  await back.click();
  await expect(problems).toContainText(reason);
});
