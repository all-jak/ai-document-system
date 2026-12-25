import type { Page } from "@playwright/test";
import { barriers, expect, openInvoice, pretend, signedIn, test } from "./support";

test.use({ storageState: signedIn("reviewer") });

const PAGES: Record<string, (page: Page) => Promise<unknown>> = {
  inbox: async (page) => {
    await page.goto("/");
    await page.getByRole("link", { name: "invoice-batch.pdf" }).waitFor();
  },
  "inbox with a file being read and one with lost pages": async (page) => {
    const read = { kind: "pdf", page_count: 40, pages_failed: 0 };
    await pretend(page, [
      { ...read, status: "processing", stage: "read", pages_done: 13 },
      { ...read, status: "needs_review", records: 37, waiting: 3, pages_failed: 2 },
    ]);
    await page.goto("/");
    await page.getByRole("link", { name: "2 pages couldn’t be read" }).waitFor();
  },
  "invoice under review": async (page) => {
    await openInvoice(page, "INV-70374", "invoice-batch.pdf");
    await page.getByRole("img", { name: /^Page/ }).waitFor();
  },
  "invoice from a ledger": async (page) => {
    await page.goto("/");
    await page.getByRole("link", { name: "bookings.csv" }).click();
    await page.getByRole("heading", { name: "bookings.csv" }).waitFor();
    await page.getByRole("table").getByRole("link").first().click();
    await page.getByRole("table", { name: "All rows" }).waitFor();
  },
  file: async (page) => {
    await page.goto("/");
    await page.getByRole("link", { name: "invoice-batch.pdf" }).click();
    await page.getByRole("heading", { name: "invoice-batch.pdf" }).waitFor();
    await page.getByRole("tab", { name: "Pages" }).click();
    await page.getByRole("img", { name: /^Page/ }).first().waitFor();
  },
  search: async (page) => {
    await page.goto("/search?q=gloves");
    await page.locator("mark").first().waitFor();
  },
  "cross-check": async (page) => {
    await page.goto("/cross-check");
    await page.getByRole("combobox", { name: "Against" }).waitFor();
  },
  activity: async (page) => {
    await page.goto("/activity?show=failed");
    await page.getByRole("row").filter({ hasText: "damaged.pdf" }).waitFor();
  },
};

for (const [name, open] of Object.entries(PAGES)) {
  test(`${name}: no known barriers, and nothing wider than the screen`, async ({ page }) => {
    await open(page);
    expect(await barriers(page)).toEqual([]);
    const [wide, screen] = await page.evaluate(() => {
      const { scrollWidth, clientWidth } = document.documentElement;
      return [scrollWidth, clientWidth];
    });
    expect(wide).toBeLessThanOrEqual(screen);
  });
}

test("choosing files to compare: no known barriers in the open list", async ({ page }) => {
  await page.goto("/cross-check");
  await page.getByRole("combobox", { name: "Check" }).click();
  await page.getByRole("option").first().waitFor();
  expect(await barriers(page, "[role=listbox]")).toEqual([]);
});

test.describe("somebody who isn't signed in", () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test("meets no known barriers at the door", async ({ page }) => {
    await page.goto("/login");
    expect(await barriers(page)).toEqual([]);
  });
});
