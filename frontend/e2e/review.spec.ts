import { expect, noHurry, openInvoice, signedIn, test } from "./support";

test.use({ storageState: signedIn("reviewer") });

test("an invoice that doesn't add up is corrected and approved", async ({ page }) => {
  await openInvoice(page, "INV-70374", "invoice-batch.pdf");
  await expect(page.getByText("2 × 8.50 is 17.00, but the line says 27.00")).toBeVisible();
  const price = page.getByLabel("Line 1, unit price");
  await price.fill("13.50");
  await expect(page.getByText("Changed, checked again when you save.")).toBeVisible();
  const address = page.url();
  await page.getByRole("button", { name: "Save and approve" }).click();
  await expect(page.getByText("Approved: INV-70374")).toBeVisible();
  await expect(page).not.toHaveURL(address);

  await page.goto(address);
  await expect(page.getByText("Approved", { exact: true })).toBeVisible();
  await expect(price).toHaveValue("13.50");
  await page.getByText("History").click();
  await expect(page.getByText("Gulzer Hossain").first()).toBeVisible();
});

test("a double click approves one invoice, and not the next one unread", async ({ page }) => {
  await openInvoice(page, "INV-11081", "invoice-batch.pdf");
  const approve = page.getByRole("button", { name: "Approve", exact: true });
  const reopen = page.getByRole("button", { name: "Reopen" });
  if (await reopen.count()) {
    await reopen.click();
    await expect(approve).toBeEnabled();
    await noHurry(page);
  }
  const waiting = async () => {
    const answer = await page.request.get("/api/v1/stats");
    return (await answer.json()).records.needs_review;
  };
  const before = await waiting();
  const address = page.url();
  const box = await approve.boundingBox();
  if (!box) throw new Error("The button isn't there.");
  const button = [box.x + box.width / 2, box.y + box.height / 2] as const;
  await page.mouse.click(...button);
  await page.waitForURL((url) => url.href !== address);
  await page.mouse.click(...button);
  await expect(page.getByText("Approved: INV-11081")).toBeVisible();
  await noHurry(page);
  await expect(page.getByText("Needs review", { exact: true })).toBeVisible();
  expect(await waiting()).toBe(before);
});

test("a second invoice on a page is typed in beside the one that was read", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "gst-invoice.png" }).click();
  await page.getByRole("tab", { name: /^Pages/ }).click();
  await page.getByRole("button", { name: "Type in another one" }).click();
  await page.getByLabel("Invoice number").fill("SLIP-7");
  await expect(page.getByRole("img", { name: /^Page 1/ })).toBeVisible();
  await noHurry(page);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Invoice SLIP-7" })).toBeVisible();
  await noHurry(page);
  // There is none in truth, and the other tests find the file as it was.
  await page.getByRole("button", { name: "Set aside" }).click();
  await expect(page.getByText("Set aside: SLIP-7")).toBeVisible();
});

test("a value is picked from the page itself", async ({ page }) => {
  await openInvoice(page, "INV-70374", "invoice-batch.pdf");
  // The other values of this invoice are fine, so nothing here is saved.
  const customer = page.getByLabel("Customer");
  if (!(await customer.isEditable())) await page.getByRole("button", { name: "Reopen" }).click();
  await expect(customer).toBeEditable();
  await customer.click();
  const paper = page.getByRole("img", { name: /^Page 8/ });
  const box = await paper.boundingBox();
  if (!box) throw new Error("The page isn't shown.");
  const at = (x: number, y: number) => [box.x + x * box.width, box.y + y * box.height] as const;
  await page.mouse.move(...at(0.05, 0.085));
  await page.mouse.down();
  await page.mouse.move(...at(0.35, 0.105), { steps: 5 });
  await page.mouse.up();
  await expect(customer).toHaveValue("Henry PLC");
});
