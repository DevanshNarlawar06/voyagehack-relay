// Capture the two product pictures on the landing page from the console in demo mode.
// Usage: node scripts/landing-shots.mjs [baseUrl]
import { chromium } from "@playwright/test";
import sharp from "sharp";

const base = process.argv[2] ?? "http://localhost:3000";
const browser = await chromium.launch({ channel: "chrome", args: ["--disable-gpu"] });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });

async function shot(name) {
  await page.waitForTimeout(1200);
  await sharp(await page.screenshot()).webp({ quality: 88 }).toFile(`public/landing/${name}.webp`);
}

await page.goto(`${base}/login`);
await page.getByRole("button", { name: "Sign in as Meera Nair" }).click();
await page.getByRole("heading", { name: "Under way" }).waitFor();
await shot("home");

await page.getByRole("link", { name: /Diya Kapoor/ }).first().click();
await page.locator('button[data-status="WAITING_HUMAN"]').waitFor();
await shot("run");
await browser.close();
