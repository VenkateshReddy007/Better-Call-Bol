import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

async function fit(page: Page) {
  const fits = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
  expect(fits).toBe(true);
}

async function firstOffer(page: Page) {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Presenter controls" })).toBeVisible();
  await page.getByRole("button", { name: "Unlock presenter" }).click();
  await page.getByRole("button", { name: "Reset demo" }).click();
  await expect(page.locator(".clocks").getByText("12:45 PM", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Load customer brief" }).click();
  await page.getByRole("button", { name: "Confirm 1:00 PM deadline" }).click();
  await page.getByRole("button", { name: "Load partner facts" }).click();
  await page.getByRole("button", { name: "Read back options" }).click();
  await expect(page.getByText("Reply to Offer 1")).toBeVisible();
  await expect(page.getByText("12:56 PM", { exact: true })).toBeVisible();
  await expect(page.getByText("1:16 PM", { exact: true })).toBeVisible();
  await fit(page);
}

test("read back and retain the biryani in a single receipt", async ({ page }, info) => {
  const faults: string[] = [];
  page.on("pageerror", (error) => faults.push(error.message));
  await firstOffer(page);
  await page.getByRole("button", { name: "Say yes" }).click();
  await expect(page.getByText("Which option do you choose?", { exact: true })).toBeVisible();
  await expect(page.getByText("0 simulated refund postings")).toBeVisible();
  await page.getByRole("button", { name: "Send without starter", exact: true }).click();
  const receipt = page.getByRole("region", { name: "Simulated receipt" });
  await expect(receipt.getByText("₹180", { exact: true })).toBeVisible();
  await expect(receipt.getByText("₹300", { exact: true })).toBeVisible();
  await expect(receipt.getByText("12:56 PM", { exact: true })).toBeVisible();
  await expect(receipt.getByText("Biryani, Lime soda")).toBeVisible();
  await expect(page.getByText("1 simulated refund posting", { exact: true })).toBeVisible();
  await fit(page);
  await page.screenshot({ path: info.outputPath("partial-receipt.png"), fullPage: true });
  expect(faults).toEqual([]);
});

test("packing delay rejects old approval before a fresh full cancellation", async ({ page }, info) => {
  const faults: string[] = [];
  page.on("pageerror", (error) => faults.push(error.message));
  await firstOffer(page);
  await page.getByRole("button", { name: "Add 10 min" }).click();
  await expect(page.getByText("Waiting for a new decision", { exact: true })).toBeVisible();
  await expect(page.getByText("Old approval rejected · 0 refund postings")).toHaveCount(0);
  await page.getByRole("button", { name: "Send without starter", exact: true }).click();
  await expect(page.getByText("Old approval rejected · 0 refund postings")).toBeVisible();
  await expect(page.getByText("Reply to Offer 2")).toBeVisible();
  await expect(page.getByRole("region", { name: "Simulated receipt" })).toHaveCount(0);
  await expect(page.getByText("0 simulated refund postings")).toBeVisible();
  await fit(page);
  await page.screenshot({ path: info.outputPath("stale-approval.png"), fullPage: true });
  await page.getByRole("button", { name: "Cancel full order", exact: true }).click();
  const receipt = page.getByRole("region", { name: "Simulated receipt" });
  await expect(receipt.getByText("₹480", { exact: true })).toHaveCount(2);
  await expect(receipt.getByText("₹0", { exact: true })).toBeVisible();
  await expect(receipt.getByText("No delivery", { exact: true })).toBeVisible();
  await expect(page.getByText("1 simulated refund posting", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("region", { name: "Simulated receipt" })).toBeVisible();
  await page.goto("/projector");
  await expect(page.getByText("Read-only display")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Presenter controls" })).toHaveCount(0);
  await fit(page);
  expect(faults).toEqual([]);
});

test("disconnected projection pauses financial controls until reconnection", async ({ page }) => {
  await firstOffer(page);
  await page.route("**/api/case", (route) => route.abort("internetdisconnected"));
  await expect(page.getByText("Showing the last verified case. Settlement controls are paused.")).toBeVisible();
  await expect(page.getByText("Handoff pending.", { exact: false })).toBeVisible();
  await expect(page.getByRole("button", { name: "Send without starter", exact: true })).toBeDisabled();
  await expect(page.getByText("0 simulated refund postings")).toBeVisible();
  await page.unroute("**/api/case");
  await expect(page.getByText("Data connected")).toBeVisible();
  await expect(page.getByRole("button", { name: "Send without starter", exact: true })).toBeEnabled();
});
