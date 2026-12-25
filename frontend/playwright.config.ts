import { defineConfig, devices } from "@playwright/test";

const address = "http://localhost:3000";
const standIn = "http://127.0.0.1:8099";
const forFilm = Boolean(process.env.WALKTHROUGH);
// Set it while writing tests, to keep the same installation from one run to the next.
const reuseExistingServer = process.env.E2E_REUSE === "1";

/**
 * Tests of the whole system in a browser. They use what `pnpm build` made together with a real
 * database, queue and workers, which scripts/dev.py starts with data of their own.
 *
 * Only the AI model is not a real one, so that the tests cost nothing and end the same way every
 * time. A server stands in for it that knows what the files in samples/ say.
 */
export default defineConfig({
  testDir: "e2e",
  // One after the other: all of them work in the same installation.
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  forbidOnly: Boolean(process.env.CI),
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: address,
    // "msedge" or "chrome" use a browser that is already there instead of a downloaded one.
    channel: process.env.BROWSER_CHANNEL,
    locale: "en-GB",
    timezoneId: "Europe/London",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "prepare", testMatch: "prepare.ts", timeout: 300_000 },
    {
      name: "desktop",
      testIgnore: "phone.spec.ts",
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } },
      dependencies: ["prepare"],
    },
    {
      name: "phone",
      testMatch: ["phone.spec.ts", "accessibility.spec.ts"],
      use: { ...devices["Pixel 7"] },
      dependencies: ["prepare"],
    },
    // Not a test, so it only runs when it is asked for. See e2e/walkthrough.ts.
    ...(forFilm
      ? [
          {
            name: "walkthrough",
            testMatch: "walkthrough.ts",
            use: {
              ...devices["Desktop Chrome"],
              viewport: { width: 1440, height: 900 },
              // The titles are drawn into the page, which its own policy would not allow.
              bypassCSP: true,
            },
          },
        ]
      : []),
  ],
  webServer: [
    ...(forFilm
      ? []
      : [
          {
            name: "AI model",
            command: "uv run python -m tests.support.model_server 8099",
            cwd: "../backend",
            url: standIn,
            reuseExistingServer,
          },
        ]),
    {
      command:
        "uv run --project ../backend python ../scripts/dev.py --name e2e --fresh --built --quiet",
      url: `${address}/login`,
      timeout: 240_000,
      reuseExistingServer,
      gracefulShutdown: { signal: "SIGTERM", timeout: 20_000 },
      // The film shows the real model, which is set up in .env.
      env: forFilm
        ? {}
        : {
            DOCINTEL_AI_MODEL: "openai-compatible:stand-in",
            DOCINTEL_AI_BASE_URL: `${standIn}/v1`,
            DOCINTEL_AI_API_KEY: "none",
          },
    },
  ],
});
