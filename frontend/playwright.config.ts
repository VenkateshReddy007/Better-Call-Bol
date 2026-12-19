import { defineConfig, devices } from "@playwright/test";
import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { randomUUID } from "node:crypto";

const root = resolve(import.meta.dirname, "..");
const port = Number(process.env.BOL_BROWSER_PORT ?? 8012);
const url = `http://127.0.0.1:${port}`;
const systemChrome = process.platform === "win32" && existsSync("C:/Program Files/Google/Chrome/Application/chrome.exe");
const channel = process.env.PLAYWRIGHT_CHANNEL ?? (systemChrome ? "chrome" : undefined);

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  reporter: "list",
  use: { baseURL: url, channel, trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "laptop", use: { ...devices["Desktop Chrome"], viewport: { width: 1366, height: 768 } } },
    { name: "mobile", use: { ...devices["Pixel 7"], defaultBrowserType: "chromium", viewport: { width: 390, height: 844 } } },
  ],
  webServer: process.env.BOL_BROWSER_EXTERNAL ? undefined : {
    cwd: root,
    command: `${process.env.BOL_TEST_PYTHON || "python"} -m uvicorn backend.app.api:create_app --factory --host 127.0.0.1 --port ${port}`,
    url: `${url}/healthz`, reuseExistingServer: false,
    env: {
      BOLNA_MODE: "local", PRESENTER_TOKEN: "", ALLOWED_ORIGINS: url,
      DATABASE_PATH: resolve(root, ".local", `browser-${randomUUID()}.sqlite3`),
    },
  },
});
