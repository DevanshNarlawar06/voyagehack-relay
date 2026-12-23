import { expect, test, type Page } from "@playwright/test";

async function open(page: Page, name: string) {
  await page.goto("/login");
  await page.getByRole("button", { name: `Sign in as ${name}` }).click();
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Home" })).toBeVisible();
  await page.goto("/chat-apps");
  await expect(page.getByRole("heading", { name: "Chat apps", level: 1 })).toBeVisible();
}

test("a person gets a code to connect WhatsApp, and the demo says it is not real", async ({ page }) => {
  await open(page, "Meera Nair");
  await expect(page.getByText("stay on this website")).toBeVisible();
  await page.getByRole("button", { name: "Connect WhatsApp" }).click();
  await expect(page.getByText(/^link [A-Z0-9]{4}-[A-Z0-9]{4}$/)).toBeVisible();
  await expect(page.getByRole("note").filter({ hasText: "nothing is sent" })).toBeVisible();
});

test("a connected app can be disconnected", async ({ page }) => {
  await open(page, "Meera Nair");
  await page.getByRole("button", { name: "Disconnect Slack" }).click();
  await expect(page.getByRole("button", { name: "Connect Slack" })).toBeVisible();
});

test("the chat apps page fits a phone", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await open(page, "Meera Nair");
  await page.getByRole("button", { name: "Connect Discord" }).click();
  await expect(page.getByText("Send this message")).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});
