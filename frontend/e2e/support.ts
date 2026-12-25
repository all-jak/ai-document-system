import { join } from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { test as base, expect, type Locator, type Page } from "@playwright/test";

export const PASSWORD = "ai-doc-system-on-this-computer";
const ROLES = ["admin", "reviewer", "viewer"] as const;
type Role = (typeof ROLES)[number];

export const sample = (filename: string) => join(__dirname, "../../samples", filename);

/** Where the cookies of somebody who is signed in are kept between the tests. */
export function signedIn(role: Role): string {
  return join(__dirname, ".auth", `${role}.json`);
}

export async function signIn(page: Page, role: Role, password = PASSWORD): Promise<void> {
  await page.getByLabel("Email").fill(`${role}@example.com`);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

/** The row of a file in the inbox. */
export function fileRow(page: Page, filename: string): Locator {
  return page.getByRole("row").filter({ has: page.getByRole("link", { name: filename }) });
}

/** Changes the first files in the inbox, for states that pass too fast or happen too rarely. */
export async function pretend(page: Page, changes: object[]): Promise<void> {
  await page.route(/\/api\/v1\/documents\?/, async (route) => {
    const response = await route.fetch();
    const { items, ...rest } = await response.json();
    const changed = items.map((file: object, index: number) => ({ ...file, ...changes[index] }));
    await route.fulfill({ response, json: { ...rest, items: changed } });
  });
}

/** Looks an invoice up by its number and opens the one that is in a certain file. */
export async function openInvoice(page: Page, number: string, filename: string): Promise<void> {
  await page.goto(`/search?q=${encodeURIComponent(number)}`);
  const results = page.getByRole("list", { name: "Results" }).getByRole("listitem");
  await results.filter({ hasText: filename }).getByRole("link", { name: number }).click();
  await expect(page.getByRole("heading", { name: `Invoice ${number}` })).toBeVisible();
  await noHurry(page);
}

/** For half a second after its buttons have changed, the review page takes no press for meant. */
export async function noHurry(page: Page): Promise<void> {
  await page.waitForTimeout(600);
}

/** What automated checks can find wrong for people who use a screen reader or a keyboard. */
export async function barriers(page: Page, within = "html"): Promise<string[]> {
  const { violations } = await new AxeBuilder({ page })
    .include(within)
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  return violations.flatMap(({ id, nodes }) =>
    nodes.map((node) => `${id}: ${node.target.join(" ")} – ${node.failureSummary}`),
  );
}

type Watched = {
  /** Fails the test when the page threw an error, broke its own security policy or was failed
   * by the server. */
  noErrors: undefined;
};

export const test = base.extend<Watched>({
  noErrors: [
    async ({ page }, use) => {
      const errors: string[] = [];
      page.on("pageerror", (error) => errors.push(error.message));
      page.on("response", (answer) => {
        if (answer.status() >= 500) errors.push(`${answer.status()} from ${answer.url()}`);
      });
      page.on("console", (message) => {
        // The browser reports every answer above 399 by itself, and some are expected.
        const expected = message.text().startsWith("Failed to load resource");
        if (message.type() === "error" && !expected) errors.push(message.text());
      });
      await use(undefined);
      expect(errors).toEqual([]);
    },
    { auto: true },
  ],
});

export { expect, ROLES };
