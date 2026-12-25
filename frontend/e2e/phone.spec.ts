import type { Locator } from "@playwright/test";
import { expect, openInvoice, pretend, signedIn, signIn, test } from "./support";

test("somebody on a phone can sign in, look around and sign out", async ({ page }) => {
  await page.goto("/login");
  await signIn(page, "viewer");
  const main = page.getByRole("navigation", { name: "Main" });
  for (const place of ["Search", "Cross-check", "Activity", "Inbox"]) {
    await main.getByRole("link", { name: place }).click();
    await expect(page.getByRole("heading", { name: place, level: 1 })).toBeVisible();
  }
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
});

test.describe("reviewing on a phone", () => {
  test.use({ storageState: signedIn("reviewer") });

  async function edges(part: Locator) {
    const box = await part.boundingBox();
    if (!box) throw new Error("This is not on the page.");
    return { left: box.x, right: box.x + box.width, top: box.y, bottom: box.y + box.height };
  }

  test("a line has its numbers below its description, without scrolling to the side", async ({
    page,
  }) => {
    await openInvoice(page, "INV-67336", "invoice-batch.pdf");
    const box = (name: string) => edges(page.getByRole("textbox", { name: `Line 1, ${name}` }));
    const description = await box("description");
    const remove = await edges(page.getByRole("button", { name: "Remove line 1" }));
    expect(description.right).toBeLessThanOrEqual(remove.left);
    let left = description.left;
    for (const column of ["quantity", "unit price", "tax %", "amount"]) {
      const number = await box(column);
      expect(number.top).toBeGreaterThanOrEqual(description.bottom);
      expect(number.left).toBeGreaterThanOrEqual(left);
      left = number.right - 1;
    }
    expect(Math.max(left, remove.right)).toBeLessThanOrEqual(page.viewportSize()?.width ?? 0);
  });

  test("the page and the buttons never cover the box that the keyboard is in", async ({ page }) => {
    await openInvoice(page, "INV-67336", "invoice-batch.pdf");
    await page.getByRole("textbox", { name: "Supplier" }).focus();
    const covered: string[] = [];
    const last = page.getByRole("textbox", { name: "Total", exact: true });
    for (let steps = 0; steps < 60; steps++) {
      const [name, isCovered] = await page.evaluate(() => {
        const box = document.activeElement ?? document.body;
        const { x, y, width, height } = box.getBoundingClientRect();
        const above = document.elementFromPoint(x + width / 2, y + height / 2);
        const name = box.getAttribute("aria-label") ?? box.id;
        return [name || box.textContent, !box.contains(above)] as const;
      });
      if (isCovered) covered.push(name ?? "?");
      if (await last.evaluate((box) => box === document.activeElement)) break;
      await page.keyboard.press("Tab");
    }
    await expect(last).toBeFocused();
    expect(covered).toEqual([]);
  });

  test("how far a file has come stands below its name, inside the list", async ({ page }) => {
    const unfinished = { status: "processing", stage: "split", kind: "pdf" };
    await pretend(page, [{ ...unfinished, page_count: 1000, pages_done: 1000 }]);
    await page.goto("/");
    const text = await edges(page.getByText("Finding the invoices on 1,000 pages"));
    const name = await edges(page.getByRole("table").getByRole("link").first());
    const list = await edges(page.getByRole("table"));
    expect(text.top).toBeGreaterThanOrEqual(name.bottom);
    expect(text.right).toBeLessThan(list.right);
  });

  // An iPhone enlarges the whole page when somebody taps a box with smaller text than this.
  test("the text in every box is at least 16 pixels high", async ({ page }) => {
    const boxes = page
      .locator("input:not([type=file]), select, textarea")
      .filter({ visible: true });
    const small = () =>
      boxes.evaluateAll((all) =>
        all
          .filter((box) => Number.parseFloat(getComputedStyle(box).fontSize) < 16)
          .map((box) => box.getAttribute("aria-label") ?? box.id),
      );
    for (const place of ["/", "/search", "/cross-check"]) {
      await page.goto(place);
      await expect(boxes.first()).toBeVisible();
      expect(await small(), place).toEqual([]);
    }
    await openInvoice(page, "INV-67336", "invoice-batch.pdf");
    await expect(page.getByRole("textbox", { name: "Line 1, amount" })).toBeVisible();
    expect(await small(), "an invoice").toEqual([]);
  });

  test("nobody is asked to drop files", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByText("up to 250 MB each")).toBeVisible();
    await expect(page.getByText("Drop files anywhere")).toBeHidden();
  });
});
