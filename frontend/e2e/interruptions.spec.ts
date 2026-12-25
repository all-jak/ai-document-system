import type { Page } from "@playwright/test";
import {
  barriers,
  expect,
  fileRow,
  noHurry,
  openInvoice,
  PASSWORD,
  sample,
  signedIn,
  signIn,
  test,
} from "./support";

/** Other people, lost connections and ended sessions: none of them costs anybody their work. */

const BATCH = "invoice-batch.pdf";
const customerOn = (page: Page) => page.getByRole("textbox", { name: "Customer" });
const saveOn = (page: Page) => page.getByRole("button", { name: "Save", exact: true });

/** Different every time, so that the tests can run again in the same installation. */
const nameBy = (whom: string) => `${whom} ${Date.now()}`;

test.describe("a correction", () => {
  test.use({ storageState: signedIn("reviewer") });

  test("meets what somebody else has entered in the meantime", async ({ page, browser }) => {
    await openInvoice(page, "INV-38261", BATCH);
    const [mine, theirs] = [nameBy("Mine"), nameBy("Theirs")];
    await customerOn(page).fill(mine);

    const elsewhere = await browser.newContext({ storageState: signedIn("admin") });
    const other = await elsewhere.newPage();
    await other.goto(page.url());
    await customerOn(other).fill(theirs);
    await noHurry(other);
    await saveOn(other).click();
    await expect(saveOn(other)).toHaveCount(0);
    await elsewhere.close();

    await saveOn(page).click();
    await expect(page.getByText(/^Someone else changed this invoice/)).toBeVisible();
    await noHurry(page);
    await page.getByRole("button", { name: "Load their changes" }).click();
    await expect(page.getByText(`Somebody else changed this to ${theirs}.`)).toBeVisible();
    await expect(customerOn(page)).toBeFocused();
    await expect(customerOn(page)).toHaveValue(mine);
    expect(await barriers(page)).toEqual([]);

    await page.getByRole("button", { name: "Keep mine" }).click();
    await saveOn(page).click();
    await expect(saveOn(page)).toHaveCount(0);
    await page.reload();
    await expect(customerOn(page)).toHaveValue(mine);
  });

  test("outlasts a lost connection, and one more press saves it", async ({ page, context }) => {
    await openInvoice(page, "33012761", BATCH);
    const mine = nameBy("Mine");
    await customerOn(page).fill(mine);
    await context.setOffline(true);
    await saveOn(page).focus();
    await page.keyboard.press("Enter");
    await expect(page.getByText(/^There is no connection to the server/)).toBeVisible();
    await expect(saveOn(page)).toBeFocused();
    await expect(customerOn(page)).toHaveValue(mine);

    await context.setOffline(false);
    await noHurry(page);
    await page.keyboard.press("Enter");
    await expect(saveOn(page)).toHaveCount(0);
    await page.reload();
    await expect(customerOn(page)).toHaveValue(mine);
    await expect(page.getByText("Passed all checks")).toBeVisible();
  });
});

test.describe("somebody with a session of their own", () => {
  const comeIn = async (page: Page) => {
    await signIn(page, "reviewer");
    await expect(page.getByRole("heading", { name: "Inbox" })).toBeVisible();
  };

  test.beforeEach(async ({ page }) => {
    await page.goto("/login");
    await comeIn(page);
  });

  test("goes on where they were when it has ended", async ({ page, browser }) => {
    await openInvoice(page, "F5502529", BATCH);
    const mine = nameBy("Mine");
    await customerOn(page).fill(mine);

    const storageState = await page.context().storageState();
    const elsewhere = await browser.newContext({ storageState });
    const headers = { origin: new URL(page.url()).origin };
    const ended = await elsewhere.request.post("/api/v1/auth/logout", { headers });
    expect(ended.ok()).toBe(true);
    await elsewhere.close();

    await saveOn(page).click();
    const door = page.getByRole("alertdialog", { name: "Sign in again" });
    await expect(door.getByLabel("Password")).toBeFocused();
    expect(await barriers(page)).toEqual([]);
    await door.getByLabel("Password").fill(PASSWORD);
    await page.keyboard.press("Enter");
    await expect(door).toHaveCount(0);

    await expect(customerOn(page)).toHaveValue(mine);
    await noHurry(page);
    await saveOn(page).click();
    await expect(saveOn(page)).toHaveCount(0);
    await page.reload();
    await expect(customerOn(page)).toHaveValue(mine);
  });

  test("is asked before signing out would lose something", async ({ page }) => {
    await openInvoice(page, "53117021", BATCH);
    const before = await customerOn(page).inputValue();
    await customerOn(page).fill("Nobody");
    await page.getByRole("button", { name: "Sign out" }).click();
    const question = page.getByRole("alertdialog", { name: "Sign out now?" });
    await expect(question).toContainText("Your changes to 53117021 aren’t saved");
    expect(await barriers(page)).toEqual([]);
    await question.getByRole("button", { name: "Cancel" }).click();
    await expect(question).toHaveCount(0);
    await expect(customerOn(page)).toHaveValue("Nobody");

    await page.getByRole("button", { name: "Sign out" }).click();
    await noHurry(page);
    await question.getByRole("button", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/login$/);
    await comeIn(page);
    await openInvoice(page, "53117021", BATCH);
    await expect(customerOn(page)).toHaveValue(before);
  });
});

test.describe("an upload", () => {
  test.use({ storageState: signedIn("reviewer") });

  test("that breaks off can be tried again", async ({ page }) => {
    await page.goto("/");
    const sending = "**/api/v1/documents?force=*";
    await page.route(sending, (route) => route.abort("connectionreset"));
    await page.getByLabel("Files to upload").setInputFiles(sample("single-invoice.pdf"));
    const uploads = page.getByRole("region", { name: "Uploads" });
    await expect(uploads).toContainText("There is no connection to the server.");

    await page.unroute(sending);
    await uploads.getByRole("button", { name: "Try again" }).click();
    await expect(fileRow(page, "single-invoice.pdf")).toContainText(/Done|Needs review/, {
      timeout: 60_000,
    });
  });
});
