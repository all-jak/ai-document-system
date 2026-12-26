import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import type { Browser, Page } from "@playwright/test";
import { expect, fileRow, noHurry, sample, signIn, test } from "./support";

/**
 * Records a walkthrough of the running app. After `pnpm build`:
 *
 *     WALKTHROUGH=1 pnpm test:e2e --project walkthrough
 *
 * leaves the film and its captions in `.local/film`. There, ffmpeg puts them together:
 *
 *     ffmpeg -i film.mp4 -vf "pad=iw:ih+88:0:0:0x0B3A3A,ass=captions.ass" \
 *       -c:v libx264 -crf 24 -pix_fmt yuv420p -movflags +faststart ../../docs/walkthrough.mp4
 */
const FOLDER = join(__dirname, "../../.local/film");
const SIZE = { width: 1440, height: 900 };

/** Read before the film starts, because a free AI model only answers so many times a minute. */
const EARLIER = [
  ["invoice-batch.pdf"],
  ["supplier-copies.pdf", "purchase-ledger.xlsx", "bookings.csv", "old-books.xls"],
  ["scanned-invoice.pdf", "scan-without-number.tiff", "photo-of-receipt.jpg", "gst-invoice.png"],
];
const NOW = ["single-invoice.pdf", "rechnung.pdf", "damaged.pdf"];

/** What is said below the picture, and when. */
class Captions {
  private readonly began = Date.now();
  private readonly lines: { at: number; text: string }[] = [];

  constructor(private readonly page: Page) {}

  /** Shows a sentence, and gives people the time to read it. */
  async say(text: string, extra = 0): Promise<void> {
    this.lines.push({ at: Date.now() - this.began, text });
    await this.page.waitForTimeout(1200 + text.length * 55 + extra);
  }

  toString(): string {
    const end = Date.now() - this.began;
    const events = this.lines.map(({ at, text }, index) => {
      const until = this.lines[index + 1]?.at ?? end;
      return `Dialogue: 0,${clock(at)},${clock(until)},Said,,0,0,0,,${text}`;
    });
    return [
      "[Script Info]",
      "ScriptType: v4.00+",
      `PlayResX: ${SIZE.width}`,
      `PlayResY: ${SIZE.height + 88}`,
      "",
      "[V4+ Styles]",
      "Format: Name, Fontname, Fontsize, PrimaryColour, Bold, Alignment, MarginL, MarginR, MarginV, BorderStyle, Outline, Shadow, Encoding",
      "Style: Said,Segoe UI,30,&H00FFFFFF,0,2,40,40,28,1,0,0,1",
      "",
      "[Events]",
      "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
      ...events,
      "",
    ].join("\n");
  }
}

function clock(milliseconds: number): string {
  const hundredths = Math.round(milliseconds / 10);
  const [hours, minutes, seconds] = [360_000, 6000, 100].map((unit) =>
    Math.floor(hundredths / unit),
  ) as [number, number, number];
  const two = (value: number) => String(value).padStart(2, "0");
  return `${hours}:${two(minutes % 60)}:${two(seconds % 60)}.${two(hundredths % 100)}`;
}

async function card(page: Page, title: string, lines: string[], seconds: number): Promise<void> {
  const said = lines.map((line) => `<p style="margin:0 0 10px">${line}</p>`).join("");
  await page.screencast.showOverlay(
    `<div style="position:fixed;inset:0;display:grid;place-content:center;text-align:center;
      background:oklch(0.945 0.03 178);color:oklch(0.3 0.05 185);font:24px/1.45 'Segoe UI',sans-serif">
      <h1 style="margin:0 0 20px;font-size:64px;font-weight:600">${title}</h1>${said}</div>`,
    { duration: seconds * 1000 },
  );
}

async function search(page: Page, words: string): Promise<void> {
  const box = page.getByRole("searchbox", { name: "Search" });
  await box.click();
  await box.fill("");
  await box.pressSequentially(words, { delay: 45 });
}

/** Fills one side of a cross-check. */
async function choose(page: Page, side: string, file: string): Promise<void> {
  const box = page.getByRole("combobox", { name: side });
  await box.click();
  await box.pressSequentially(file.slice(0, 8), { delay: 60 });
  await page.getByRole("option", { name: file }).click();
  await page.keyboard.press("Escape");
}

async function sendEarlier(browser: Browser): Promise<void> {
  const context = await browser.newContext();
  const page = await context.newPage();
  await page.goto("/login");
  await signIn(page, "reviewer");
  for (const files of EARLIER) {
    await expect(page.getByRole("heading", { name: "Inbox" })).toBeVisible();
    if (await fileRow(page, files[0] ?? "").count()) continue; // from an earlier take
    await page.getByLabel("Files to upload").setInputFiles(files.map(sample));
    for (const name of files) await expect(fileRow(page, name)).toBeVisible();
    await page.getByRole("button", { name: /^Being read/ }).click();
    await expect(page.getByText("Nothing is being read")).toBeVisible({ timeout: 300_000 });
    await page.goto("/");
  }
  await context.close();
}

test("a walkthrough", async ({ browser, page }) => {
  test.setTimeout(1_200_000);
  await sendEarlier(browser);
  await mkdir(FOLDER, { recursive: true });
  await page.goto("/login");
  await page.screencast.start({ path: join(FOLDER, "film.mp4"), size: SIZE });
  await page.screencast.showActions({
    duration: 700,
    style: { highlight: "outline: 3px solid oklch(0.45 0.075 183)", title: "display: none" },
  });
  const captions = new Captions(page);
  const menu = page.getByRole("navigation").first();
  const heading = (name: string) => page.getByRole("heading", { name, exact: true });

  await card(
    page,
    "AI Doc System",
    [
      "Invoices read, checked and compared",
      "The running app with a real AI model, recorded at normal speed",
    ],
    5,
  );
  await captions.say("Everyone signs in with their own account, as a viewer, reviewer or admin.");
  await signIn(page, "reviewer");
  await expect(heading("Inbox")).toBeVisible();

  // --- Files ---
  await captions.say("The inbox takes PDF, JPG, PNG, TIFF, XLSX, XLS and CSV files.");
  await captions.say(
    "Nine files are here already: PDFs, scans, a photo and ledgers. Three more are sent now.",
  );
  await page.getByLabel("Files to upload").setInputFiles(NOW.map(sample));
  await expect(fileRow(page, "damaged.pdf")).toContainText("can't be opened");
  await fileRow(page, "damaged.pdf").hover();
  await captions.say("The damaged one says what is wrong with it, and holds nothing else up.");
  for (const name of ["single-invoice.pdf", "rechnung.pdf"]) {
    await expect(fileRow(page, name)).toContainText(/Done|Needs review/, { timeout: 60_000 });
  }
  await captions.say("The others are done: the AI model takes a few seconds for each invoice.");

  // --- Review ---
  await menu.getByRole("link", { name: /^Review/ }).click();
  await expect(heading("Invoice INV-67336")).toBeVisible();
  await captions.say(
    "Only what is wrong or unclear comes to a person. The rest went through by itself.",
  );
  await captions.say("On the left the page, on the right what was read from it.");
  for (const name of ["Supplier", "Invoice date", "Subtotal"]) {
    await page.getByLabel(name, { exact: true }).click();
    await page.waitForTimeout(900);
  }
  await page.getByLabel("Total", { exact: true }).click();
  await captions.say("The total is 9.00 too low. That is how it is printed, so a person decides.");
  await page.getByRole("button", { name: "Set aside" }).click();

  await expect(heading("Invoice INV-70374")).toBeVisible();
  await captions.say("The next one opens by itself. Here, 2 × 8.50 is not 27.00.");
  const price = page.getByLabel("Line 1, unit price");
  await price.click();
  await price.fill("13.50");
  await captions.say("A correction is written in blue. Saving it runs every check again.");
  await page.getByRole("button", { name: "Save and approve" }).click();
  await expect(page.getByText("Approved: INV-70374")).toBeVisible();
  await captions.say("Who changed what, and when, is kept with the invoice.");

  // --- A scan and a photo ---
  await menu.getByRole("link", { name: "Inbox" }).click();
  await page.getByRole("link", { name: "scan-without-number.tiff" }).click();
  await expect(heading("scan-without-number.tiff")).toBeVisible();
  await page.getByRole("link", { name: /^Review 1 invoice/ }).click();
  await expect(heading("Invoice without a number")).toBeVisible();
  await captions.say(
    "A scan without an invoice number. The field stays empty, because nothing is made up.",
  );
  await menu.getByRole("link", { name: "Inbox" }).click();
  await page.getByRole("link", { name: "photo-of-receipt.jpg" }).click();
  await page.getByRole("link", { name: /^Review 1 invoice/ }).click();
  await expect(page.getByRole("heading", { name: /^Receipt/ })).toBeVisible();
  await captions.say(
    "A bad photo. What was hard to read is marked, for a person to compare with the picture.",
    1500,
  );

  // --- Cross-check ---
  await menu.getByRole("link", { name: "Cross-check" }).click();
  await expect(heading("Cross-check")).toBeVisible();
  await captions.say("A cross-check compares files with each other: a PDF with a ledger in Excel.");
  await choose(page, "Check", "invoice-batch.pdf");
  await choose(page, "Against", "purchase-ledger.xlsx");
  await page.getByRole("button", { name: "Compare" }).click();
  await expect(heading("invoice-batch.pdf against purchase-ledger.xlsx")).toBeVisible();
  await captions.say("What agrees, what differs and what is missing on either side.", 1500);
  const changed = page
    .getByRole("table", { name: "Invoices side by side" })
    .getByRole("rowgroup")
    .filter({ hasText: "+90.00" });
  await changed.getByRole("link").click();
  await expect(page.getByRole("table", { name: "Purchase ledger" })).toBeVisible();
  await captions.say("The ledger says 90.00 more. Both originals stand side by side.", 1500);

  // --- Copies ---
  await menu.getByRole("link", { name: "Inbox" }).click();
  await page.getByRole("link", { name: "supplier-copies.pdf" }).click();
  const problems = page.getByRole("list", { name: "Problems with this file" });
  await expect(problems).toContainText("already received in invoice-batch.pdf");
  await captions.say("Here a supplier sent invoices a second time. They are recognised as copies.");
  await problems.getByRole("link", { name: "Cross-check both" }).click();
  await page.getByRole("button", { name: "Compare" }).click();
  await expect(heading("invoice-batch.pdf against supplier-copies.pdf")).toBeVisible();
  await captions.say(
    "Two PDFs are compared the same way. One of the copies asks for 12.50 more.",
    1500,
  );
  await menu.getByRole("link", { name: "Inbox" }).click();
  await page.getByRole("link", { name: "supplier-copies.pdf" }).click();
  await expect(problems).toContainText("already received in invoice-batch.pdf");
  await noHurry(page);
  await problems.getByRole("button", { name: /^Set aside all/ }).click();
  await expect(problems).toContainText("are set aside");
  await captions.say("One press sets all of them aside, so that nothing is paid twice.");

  // --- Search ---
  await menu.getByRole("link", { name: "Search" }).click();
  const results = page.getByRole("list", { name: "Results" }).getByRole("listitem");
  await captions.say("Search takes numbers, amounts, names or a description.");
  await search(page, "10,762.62");
  await expect(results.first()).toContainText("INV-70374");
  await page.waitForTimeout(1500);
  await search(page, "something to protect my hands");
  await expect(results.first()).toContainText(/gloves/i);
  await captions.say(
    "None of these words is on the invoice. It was found by what they mean: safety gloves.",
  );

  // --- History and activity ---
  await menu.getByRole("link", { name: "Inbox" }).click();
  await page.getByRole("link", { name: "invoice-batch.pdf" }).click();
  await page.getByRole("tab", { name: "History" }).click();
  await captions.say("Each file keeps its history: every step, every decision, and who made it.");
  await menu.getByRole("link", { name: "Activity" }).click();
  const failed = page.getByRole("row").filter({ hasText: "damaged.pdf" });
  await expect(failed).toBeVisible();
  await captions.say("Whatever failed is listed with the reason, and can be tried again.");
  await failed.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("Trying again: damaged.pdf")).toBeVisible();
  await captions.say("This one fails again, because the file really is damaged.");

  await card(
    page,
    "Where to go from here",
    [
      "README.md: how to start it, and what it can't do",
      "docs/evaluation-report.md: how well it works, measured",
      "/docs on a running server: the API for other systems",
    ],
    6,
  );
  await page.screencast.stop();
  await writeFile(join(FOLDER, "captions.ass"), String(captions));
});
