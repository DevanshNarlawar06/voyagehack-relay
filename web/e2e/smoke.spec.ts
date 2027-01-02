import { expect, test, type Page } from "@playwright/test";

// The WP10a acceptance journey (PRD 21): login, home, resolve a task, activate a policy, kill switch.

// Ishaan Kulkarni, waiting to be shortlisted in the demo data.
const APPLICANT = "APP-CCD4EE8E";

async function signIn(page: Page, name: string) {
  await page.goto("/login");
  await page.getByRole("button", { name: `Sign in as ${name}` }).click();
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Home" })).toBeVisible();
}

// Fixture state lives in the page, so the journey moves with in-app links rather than reloads.
const FOLDED = ["Company", "Chat apps", "Data requests", "Runs", "Insights", "Policies", "Controls", "Audit", "Registry"];

async function go(page: Page, label: string) {
  const nav = page.getByRole("navigation", { name: "Main" });
  const link = nav.getByRole("link", { name: label });
  // Less used pages are folded away until asked for.
  if (FOLDED.includes(label) && !(await link.isVisible())) await nav.getByText("More pages").click();
  await link.click();
}

/** The inbox and Home show work as one box per area. */
const box = (page: Page, label: string) =>
  page.getByRole("list", { name: "Work by area" }).getByRole("link", { name: new RegExp(`^${label}`) });

test("signed-out visitors see the welcome page and can go on to sign in", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/welcome$/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Stop chasing");
  await page.getByRole("link", { name: "Try the demo" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});

test("the landing page introduces each agent and lets a visitor decide", async ({ page }) => {
  await page.goto("/welcome");
  await expect(page.getByRole("heading", { level: 3, name: "Folio" })).toBeVisible();
  for (const name of ["Dispatch", "Tempo"]) {
    await page.getByRole("button", { name }).click();
    await expect(page.getByRole("heading", { level: 3, name })).toBeVisible();
    await expect(page.getByRole("heading", { level: 3, name: "Folio" })).toBeHidden();
  }
  await page.getByRole("button", { name: "Ask for a new scan" }).click();
  await expect(page.getByRole("status")).toContainText("Tempo is asking for a new one");
  await expect(page.getByRole("status")).toBeFocused();
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(page.getByRole("button", { name: "Use the PAN name" })).toBeVisible();
});

test("the film starts silent, and plays from the start with sound when asked", async ({ page }) => {
  await page.goto("/welcome");
  const film = page.getByLabel("The Relay film");
  await film.scrollIntoViewIfNeeded();
  await expect(film).toHaveJSProperty("muted", true);
  await page.getByRole("button", { name: "Play with sound" }).click();
  await expect(film).toHaveJSProperty("muted", false);
  await expect(film).toHaveJSProperty("controls", true);
  await expect(film).toBeFocused();
});

for (const path of ["/welcome", "/login"]) {
  test(`${path} fits a phone, with less motion too`, async ({ page }) => {
    await page.setViewportSize({ width: 360, height: 740 });
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeInViewport();
    // The landing page clips its sides, so look for content wider than the screen as well as for scrolling.
    const wide = await page.evaluate(() =>
      [...document.querySelectorAll("h1, h2, h3, p, a, button, input")]
        .filter((el) => el.getBoundingClientRect().right > innerWidth + 1)
        .map((el) => el.textContent),
    );
    expect(wide).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
  });
}

test("the welcome desk fills up, then waits for a person to approve the laptop", async ({ page }) => {
  await page.goto("/welcome/desk");
  const status = page.getByTestId("desk-status");
  const laptop = page.getByRole("img", { name: /Good morning, Diya/ });
  await expect(page.getByRole("button", { name: "Approve it" })).toBeVisible({ timeout: 15_000 });
  await expect(status).toHaveText("The laptop needs your yes");
  await expect(laptop).toHaveCount(0);

  await page.getByRole("button", { name: "Approve it" }).click();
  await expect(status).toHaveText("Diya is ready for day one");
  await expect(status).toBeFocused();
  await expect(laptop).toBeVisible();

  await page.getByRole("button", { name: "Play again" }).click();
  await expect(laptop).toHaveCount(0);

  await page.getByRole("button", { name: "Hand them to Relay" }).click();
  await expect(page.getByRole("heading", { name: "Done, and you sent none of them" })).toBeVisible();
  await expect(page.getByText("Laptop approved")).toBeVisible();
});

test("the welcome page skips the animation for people who asked for less motion", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/welcome/desk");
  await expect(page.getByRole("button", { name: "Approve it" })).toBeVisible({ timeout: 3_000 });
  const book = page.getByRole("img", { name: "An open book with a page turning" });
  await book.scrollIntoViewIfNeeded();
  await expect.poll(() => book.evaluate((el: HTMLImageElement) => el.currentSrc)).toContain("/welcome/folio.webp");
});

test("the welcome page fits a phone and every picture loads", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/welcome/desk");
  await expect(page.getByRole("button", { name: "Approve it" })).toBeInViewport({ timeout: 15_000 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
  await page.getByRole("link", { name: "Try the demo" }).scrollIntoViewIfNeeded();
  await expect
    .poll(() => page.evaluate(() => [...document.images].filter((i) => !i.complete || !i.naturalWidth).map((i) => i.src)))
    .toEqual([]);
});

test("the sign-in form signs in a demo account by email", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Work email").fill("hr.admin@tbo-demo.test");
  await page.getByLabel("Password").fill("anything");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Home" })).toBeVisible();
});

test("the full governance journey", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await expect(page.getByRole("heading", { name: "Seven decisions need you" })).toBeVisible();
  await expect(page.getByRole("note")).toContainText("Demo data");

  // Resolve a conflict; going against the suggestion requires a reason.
  await go(page, "Inbox");
  await page.getByRole("region", { name: "Due soon" }).getByRole("link", { name: /Vivaan Reddy/ }).click();
  const card = page.getByRole("region", { name: "Selected task" });
  await expect(card.getByText("Analysis", { exact: true })).toBeVisible();
  await expect(card.getByText(/^Likely cause:/)).toBeVisible();
  await card.getByRole("button", { name: "Request new document" }).click();
  await expect(card.getByRole("button", { name: /Record decision/ })).toBeDisabled();
  await card.getByLabel("Reason").fill("The scan is unreadable");
  await card.getByRole("button", { name: /Record decision/ }).click();
  await expect(page.getByRole("status")).toContainText("Decision recorded");
  await expect(page.getByRole("heading", { name: "PAN name does not match the offer" })).toBeHidden();

  // Activate a policy: blocked until a change passes its tests.
  await go(page, "Policies");
  const editor = page.getByLabel("Policy YAML");
  await expect(editor).toHaveValue(/version: 1/);
  const activate = page.getByRole("button", { name: "Activate" });
  await expect(activate).toBeDisabled();
  const yaml = await editor.inputValue();
  await editor.fill(yaml.replace("version: 1", "version: 2").replace("150000", "100000"));
  await expect(page.getByText("Changes from active v1")).toBeVisible();
  await page.getByRole("button", { name: "Run tests" }).click();
  await expect(page.getByText("3 of 3 passed")).toBeVisible();
  await activate.click();
  await expect(page.getByRole("status")).toContainText("Version 2 is active");

  // Kill switch on and off.
  await go(page, "Controls");
  await page.getByRole("button", { name: "Pause all runs" }).click();
  await expect(page.getByText("Global: *")).toBeVisible();
  await page.getByRole("button", { name: "Release all runs" }).click();
  await expect(page.getByText("No kill switches are on.")).toBeVisible();
});

test("a failing policy test blocks activation", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Policies");
  const editor = page.getByLabel("Policy YAML");
  await expect(editor).toHaveValue(/version: 1/);
  await editor.fill((await editor.inputValue()).replace("150000", "100000"));
  await page.getByRole("button", { name: "Run tests" }).click();
  await expect(page.getByText("2 of 3 passed")).toBeVisible();
  await expect(page.getByRole("button", { name: "Activate" })).toBeDisabled();
});

test("run detail shows the stages, who has it, and explains a step", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Runs");
  await page.getByRole("link", { name: /Diya Kapoor/ }).click();
  const node = page.locator('button[data-status="WAITING_HUMAN"]');
  await expect(node).toContainText("Order laptop");
  await expect(node).toBeInViewport();
  await expect(page.getByText("With IT spend approver")).toBeVisible();
  await expect(page.getByText("laptop_high_spend").first()).toBeVisible();
  await expect(page.getByRole("group", { name: "Set up, all at once" })).toContainText("Finance");
  await expect(page.getByText("1 needs a person")).toBeVisible();
  await page.getByRole("button", { name: /Compute terms/ }).click();
  await expect(page.getByRole("heading", { name: "Compute terms" })).toBeVisible();
});

test("the audit explorer shows what left the system, masked", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Audit");
  await page.getByRole("button", { name: /documents\.extract/ }).click();
  await expect(page.getByRole("heading", { name: "What left our system" })).toBeVisible();
  await expect(page.getByText(/PAN: <PAN_1>/)).toBeVisible();
  await page.getByRole("button", { name: "Verify chain" }).click();
  await expect(page.getByText(/Chain intact/)).toBeVisible();
  await page.getByLabel("Effect").selectOption("DENY");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByRole("button", { name: /documents\.extract/ })).toBeHidden();
  await page.getByLabel("Action contains").fill("nothing-matches");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByText("No events match")).toBeVisible();
});

test("employees show a record without document contents", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Employees");
  await page.getByRole("button", { name: "Show record for Aarav Mehta" }).click();
  await expect(page.getByText("Each time a file is opened, it is recorded.")).toBeVisible();
  await expect(page.getByText("Pre hire created")).toBeVisible();
});

test("the registry lists workflow versions", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Registry");
  await expect(page.getByRole("rowheader", { name: "Onboarding" })).toBeVisible();
});

test("chat answers with a source, and says when it goes to a person", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Ask Relay");
  await page.getByRole("button", { name: "How many leaves do I get in probation?" }).click();
  await expect(page.getByText(/Source: Leave during probation/)).toBeVisible();
  await page.getByLabel("Your message").fill("the coffee machine is broken");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText("Sent to a person")).toBeVisible();
});

const PDF = { name: "pan.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.7 synthetic") };

test("a joiner uploads with no account, and consent is explicit", async ({ page }) => {
  await page.goto("/upload?token=one-time");
  const send = page.getByRole("button", { name: "Send my documents" });
  await expect(send).toBeDisabled();
  await page.getByLabel("PAN card").setInputFiles(PDF);
  await expect(send).toBeDisabled(); // nothing is ticked for them
  await page.getByLabel("Verify my identity").check();
  await send.click();
  await expect(page.getByRole("heading", { name: /we have your documents/ })).toBeVisible();
});

test("an oversized file is caught before upload, and a bare link explains itself", async ({ page }) => {
  await page.goto("/upload?token=t");
  await page.getByLabel("PAN card").setInputFiles({ ...PDF, buffer: Buffer.alloc(10 * 1024 * 1024 + 1) });
  await expect(page.getByText(/larger than 10 MB/)).toBeVisible();
  await page.goto("/upload");
  await expect(page.getByRole("heading", { name: "This link is incomplete" })).toBeVisible();
});

test("roles limit what a user can do", async ({ page }) => {
  await signIn(page, "Leela Iyer");
  await expect(page.getByRole("link", { name: "Hiring" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Workflows" })).toHaveCount(0);
  await expect(page.getByRole("complementary").getByText("Auditor", { exact: true })).toBeVisible();
  await go(page, "Controls");
  await expect(page.getByRole("button", { name: "Pause all runs" })).toBeDisabled();
  await go(page, "Inbox");
  await box(page, "Onboarding").click();
  await page.getByRole("region", { name: "With other people" }).getByRole("link").first().click();
  await expect(page.getByText(/Only someone with the/).first()).toBeVisible();
  await expect(page.getByRole("button", { name: /Record decision/ })).toHaveCount(0);
});

test("insights compares workflows", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Insights");
  await expect(page.getByText("Step automation")).toBeVisible();
  await expect(page.getByText("Runs by status")).toBeVisible();
  const table = page.getByRole("table", { name: "By workflow" });
  await expect(table.getByRole("rowheader", { name: "Onboarding" })).toBeVisible();
  await expect(table.getByRole("rowheader", { name: "Exit" })).toBeVisible();
});

test("a person raises a data request and sees it listed", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Data requests");
  await expect(page.getByRole("rowheader", { name: "Neha Gupta" })).toBeVisible();
  await page.getByRole("button", { name: "See my data" }).click();
  await expect(page.getByRole("status")).toContainText("Request raised");
  await expect(page.getByRole("rowheader", { name: "Meera Nair" })).toBeVisible();
  const correct = page.getByRole("button", { name: "Correct my data" });
  await expect(correct).toBeDisabled(); // a correction must say what to fix
  await page.getByLabel(/What should change/).fill("My surname is Singh, not Sing");
  await correct.click();
  await expect(page.getByRole("cell", { name: "Correction" })).toBeVisible();
});

test("erasing your data asks first, and can be called off", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Data requests");
  const erase = page.getByRole("button", { name: "Erase my data" });
  const confirm = page.getByRole("group", { name: "Confirm erasure request" });
  await erase.click();
  await confirm.getByRole("button", { name: "Cancel" }).click();
  await expect(confirm).toBeHidden();
  await expect(page.getByRole("cell", { name: "Erasure" })).toHaveCount(0);
  await erase.click();
  await confirm.getByRole("button", { name: "Send erasure request" }).click();
  await expect(page.getByRole("cell", { name: "Erasure" })).toBeVisible();
});

for (const { who, name, raises, opensRuns } of [
  { who: "HR Ops", name: "Rohan Das", raises: true, opensRuns: true },
  { who: "a manager", name: "Arjun Rao", raises: true, opensRuns: false },
  { who: "an auditor", name: "Leela Iyer", raises: false, opensRuns: true },
  { who: "an approver", name: "Kabir Shah", raises: false, opensRuns: false },
]) {
  test(`the data requests page offers ${who} only what they can use`, async ({ page }) => {
    await signIn(page, name);
    await go(page, "Data requests");
    await expect(page.getByRole("rowheader", { name: "Neha Gupta" })).toBeVisible();
    await expect(page.getByRole("button", { name: "See my data" })).toHaveCount(raises ? 1 : 0);
    await expect(page.getByRole("link", { name: "View run" })).toHaveCount(opensRuns ? 1 : 0);
  });
}

test("linked runs point both ways between onboarding and probation", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Runs");
  await page.getByLabel("Workflow").selectOption("onboarding_probation");
  await expect(page).toHaveURL(/workflow=onboarding_probation/);
  await expect(page.getByRole("link", { name: /Diya Kapoor/ })).toBeHidden();
  await page.getByRole("link", { name: /Neha Gupta/ }).click();
  const linked = page.getByRole("heading", { name: "Linked runs" }).locator("..");
  await expect(linked).toContainText("Started by");
  await linked.getByRole("link", { name: "Onboarding", exact: true }).click();
  await expect(page).toHaveURL(/\/runs\/run-0024$/);
  const back = page.getByRole("heading", { name: "Linked runs" }).locator("..");
  await expect(back.getByRole("link", { name: "Onboarding probation" })).toBeVisible();
});

test("a manager accepts a resignation with a release date or a buyout, not both", async ({ page }) => {
  await signIn(page, "Arjun Rao");
  await go(page, "Inbox");
  await box(page, "Leaving").click();
  await page.getByRole("region", { name: "Yours to decide" }).getByRole("link", { name: /Kiran Rao/ }).click();
  const card = page.locator("form").filter({
    has: page.getByRole("group", { name: "Options for Accept resignation" }),
  });
  await card.getByRole("button", { name: "Accept", exact: true }).click();
  const release = card.getByLabel("Release date");
  const buyout = card.getByLabel("Buyout of the notice period agreed");
  await release.fill("2026-12-18");
  await expect(buyout).toBeDisabled();
  await release.fill("");
  await expect(buyout).toBeEnabled();
  await buyout.check();
  await expect(release).toBeDisabled();
  await card.getByRole("button", { name: /Record decision/ }).click();
  await expect(page.getByRole("heading", { name: "Accept resignation" })).toBeHidden();
  await expect(page.getByRole("status")).toContainText("Accept resignation: Accept");
});

test("an employee on notice shows the last day and links to every workflow", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Employees");
  await expect(page.getByText("Last day 2026-12-18")).toBeVisible();
  await page.getByRole("button", { name: "Show record for Kiran Rao" }).click();
  await page.getByRole("link", { name: "Exit", exact: true }).click();
  await expect(page).toHaveURL(/\/runs\/run-0033$/);
  await go(page, "Employees");
  await page.getByRole("button", { name: "Show record for Neha Gupta" }).click();
  await expect(page.getByRole("link", { name: "Onboarding probation" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Onboarding", exact: true })).toBeVisible();
});

test("HR adds a new hire, and only an approved offer can start onboarding", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "New hires");
  await page.getByRole("button", { name: "Add a new hire" }).click();
  await page.getByLabel("Full name").fill("Dev Rao");
  await page.getByLabel("Personal email").fill("dev.rao@relay.test");
  await page.getByLabel("Role").fill("Analyst");
  await page.getByLabel("Reports to").selectOption({ index: 1 });
  await page.getByLabel("Joining date").fill("2099-01-05");
  await page.getByLabel("Annual pay in INR").fill("900000");
  await page.getByRole("button", { name: "Send for approval" }).click();
  const added = page.getByRole("listitem").filter({ hasText: "Dev Rao" });
  await expect(added).toContainText("Waiting for approval");
  await expect(added.getByRole("button")).toHaveCount(0);
  await page.getByRole("button", { name: "Start onboarding for Ira Menon" }).click();
  await expect(page.getByRole("listitem").filter({ hasText: "Ira Menon" })).toContainText("Onboarding started");
});

test("a finished run shows its evaluation and HR can review it", async ({ page }) => {
  await signIn(page, "Rohan Das");
  await go(page, "Insights");
  const totals = page.getByRole("region", { name: "Run evaluations" });
  await expect(totals).toContainText("25 of 26 finished runs passed all checks");
  await totals.getByRole("link", { name: /Sara Menon/ }).click();
  const evaluation = page.getByRole("region", { name: "Evaluation" });
  await expect(evaluation.getByText("Setup payroll failed.")).toBeVisible();
  await evaluation.getByRole("button", { name: "Problem found" }).click();
  await expect(evaluation.getByText(/Problem found by Rohan Das/)).toBeVisible();
  await go(page, "Insights");
  await expect(totals.getByRole("link", { name: /Sara Menon/ })).toBeHidden();
});

test("a run that has not ended has no evaluation", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await page.goto("/runs/run-0030");
  await expect(page.getByRole("heading", { name: /Diya Kapoor/ })).toBeVisible();
  await expect(page.getByRole("region", { name: "Evaluation" })).toBeHidden();
});

test("insights estimates a month from typed volumes", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Insights");
  await expect(page.getByText("Enter a volume")).toBeVisible();
  await page.getByLabel("Onboarding a month").fill("100");
  await expect(page.getByText("Enter a volume")).toBeHidden();
});

test("an employee can choose the confidential route in chat", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Ask Relay");
  await page.getByLabel(/Keep this confidential/).check();
  await page.getByLabel("Your message").fill("Something is wrong in my team");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText(/in confidence/)).toBeVisible();
  await expect(page.getByLabel(/Keep this confidential/)).not.toBeChecked();
});

test("home leads with your most urgent decision and opens it in the inbox", async ({ page }) => {
  await signIn(page, "Arjun Rao");
  await expect(page.getByRole("heading", { name: "Four decisions need you" })).toBeVisible();
  await expect(page.getByRole("link", { name: /Inbox/ })).toContainText("4");
  await page.getByRole("region", { name: "Due soon" }).getByRole("link").first().click();
  await expect(page.getByRole("region", { name: "Selected task" })).toContainText("Confirm probation");
});

test("home says so when nothing is waiting for you", async ({ page }) => {
  await signIn(page, "Leela Iyer");
  await expect(page.getByRole("heading", { name: "Nothing needs you right now" })).toBeVisible();
  await expect(page.getByRole("list", { name: "Work by area" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: /waiting on other people/ })).toBeVisible();
});

test("values that disagree are compared side by side, with the difference marked", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Inbox");
  await page.getByRole("region", { name: "Due soon" }).getByRole("link", { name: /Vivaan Reddy/ }).click();
  await expect(page.getByRole("region", { name: "Selected task" }).locator("mark")).toHaveText("K");
});

test("home opens the new hire form", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await page.getByRole("link", { name: "Add a new hire" }).click();
  await expect(page.getByLabel("Full name")).toBeVisible();
});

test("the run record hides routine checks until asked", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Runs");
  await page.getByRole("link", { name: /Diya Kapoor/ }).click();
  await expect(page.getByText(/employee\.create, by/)).toBeHidden();
  await page.getByRole("button", { name: /Show all \d+ entries/ }).click();
  await expect(page.getByText(/employee\.create, by/)).toBeVisible();
});

test("the console starts dark, and remembers light mode", async ({ page }) => {
  await signIn(page, "Meera Nair");
  const html = page.locator("html");
  await expect(html).toHaveClass(/dark/);
  await page.getByRole("button", { name: "Switch to light mode" }).click();
  await expect(html).not.toHaveClass(/dark/);
  await page.reload();
  await expect(page.getByRole("button", { name: "Switch to dark mode" })).toBeVisible();
  await expect(html).not.toHaveClass(/dark/);
});

test("home sums up the rest in one line, and shows work that stopped", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await expect(page.getByRole("list", { name: "Everything else" })).toContainText("9 being considered");
  await expect(page.getByRole("region", { name: "Stopped, needs a look" })).toContainText("Sara Menon");
});

test("the agents page says what each agent is doing now", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Agents");
  await expect(page.getByText("done this week")).toHaveCount(5);
});

test("a closed box gives a short look inside on hover and on keyboard focus", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Inbox");
  // Home has the same box in another place, so wait until the inbox is open before measuring.
  await expect(page.getByRole("heading", { name: "Inbox", level: 1 })).toBeVisible();
  const hiring = box(page, "Hiring");
  const peek = hiring.locator("[data-peek]");
  await expect(peek).toHaveCSS("opacity", "0");
  const before = await hiring.boundingBox();
  await hiring.hover();
  await expect(peek).toHaveCSS("opacity", "1");
  await expect(peek).toContainText("Choose who to meet");
  await expect(peek).toContainText("and 4 more");
  expect(await hiring.boundingBox()).toEqual(before); // nothing moves under the pointer
  await page.mouse.move(0, 0);
  await expect(peek).toHaveCSS("opacity", "0");
  await page.getByRole("region", { name: "Due soon" }).getByRole("link").last().focus();
  await page.keyboard.press("Tab");
  await expect(hiring).toBeFocused();
  await expect(peek).toHaveCSS("opacity", "1");
});

test("an opened box shows each applicant once, and leads to their page", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Inbox");
  await box(page, "Hiring").click();
  const mine = page.getByRole("region", { name: "Yours to decide" });
  await expect(mine.getByRole("link")).toHaveCount(6);
  await expect(mine.getByRole("link", { name: /Rhea Thomas/ })).toContainText("4+ years in travel operations");
  await mine.getByRole("link", { name: /Rhea Thomas/ }).click();
  await expect(page.getByRole("heading", { name: "Rhea Thomas", level: 1 })).toBeVisible();
  await page.goBack();
  await expect(mine.getByRole("link")).toHaveCount(6);
});

test("names stay hidden in the inbox too, until someone is shortlisted", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Hiring");
  await page.getByLabel("Hide names until shortlisted").check();
  await go(page, "Inbox");
  await expect(box(page, "Hiring")).toContainText("Name hidden");
  await box(page, "Hiring").click();
  await expect(page.getByRole("heading", { name: "Choose who to meet" })).toBeVisible();
  await expect(page.getByText("Rhea Thomas")).toHaveCount(0);
});

test("HR sees how a score was made, and must say why before turning someone down", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Hiring");
  await page.getByRole("navigation", { name: "Jobs" }).getByRole("link", { name: /Key Account Manager/ }).click();
  await page.getByRole("link", { name: "Ishaan Kulkarni" }).click();
  await expect(page.getByRole("table", { name: "How the score was made" })).toContainText("Total");
  const need = page.getByRole("button", { name: "3+ years managing business accounts" });
  await need.click();
  await expect(need).toHaveAttribute("aria-pressed", "true");

  // What Folio saw has no contact details.
  const resume = page.getByRole("region", { name: "Resume" });
  await expect(resume).toContainText("Date of birth");
  await resume.getByRole("button", { name: "Show what Folio saw" }).click();
  await expect(resume).toContainText("[hidden]");
  await expect(resume).not.toContainText("12/04/1994");

  const turn = page.getByRole("region", { name: "Your turn" });
  await turn.getByRole("button", { name: "No", exact: true }).click();
  await expect(turn.getByRole("alert")).toContainText("Please say why");
  await turn.getByLabel(/Your reason/).fill("We need someone in Mumbai");
  await turn.getByRole("button", { name: "No", exact: true }).click();
  await expect(page.getByText("Not going ahead")).toBeVisible();
  await expect(turn).toBeHidden();
});

test("a manager gets the score only after sending interview notes, then decides", async ({ page }) => {
  await signIn(page, "Arjun Rao");
  await go(page, "Hiring");
  await page.getByRole("navigation", { name: "Jobs" }).getByRole("link", { name: /Software Engineer/ }).click();
  await page.getByRole("link", { name: "Zoya Fernandes" }).click();
  await expect(page.getByText("out of 100")).toHaveCount(0);
  const turn = page.getByRole("region", { name: "Your turn" });
  await turn.getByLabel("Interview notes").fill("Clear and careful");
  await turn.getByLabel("Would hire", { exact: true }).check();
  await turn.getByRole("button", { name: "Send notes" }).click();
  await expect(page.getByText("out of 100", { exact: true })).toBeVisible();
  await turn.getByRole("button", { name: "Yes, hire" }).click();
  await expect(page.getByText("Prepare the offer", { exact: true })).toBeVisible();
});

test("a chosen applicant's details fill the offer form", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Hiring");
  await page.getByRole("link", { name: "Harpreet Bedi" }).click();
  await page.getByRole("link", { name: "Prepare the offer" }).click();
  await expect(page.getByRole("heading", { name: "Offer for Harpreet Bedi" })).toBeVisible();
  await expect(page.getByLabel("Role")).toHaveValue("Travel Operations Lead");
});

test("names can stay hidden until someone is shortlisted", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Hiring");
  await page.getByLabel("Hide names until shortlisted").check();
  await expect(page.getByRole("link", { name: "Rhea Thomas" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Harpreet Bedi" })).toBeVisible();
});

test("search finds an applicant by a word in their resume", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await page.getByRole("searchbox", { name: "Search people" }).fill("coach departures");
  await page.getByRole("list", { name: "People found" }).getByRole("link", { name: /Harpreet Bedi/ }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Harpreet Bedi" })).toBeVisible();
});

test("HR changes a workflow, reviews it and makes it live, but cannot remove a person's decision", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Workflows");
  const steps = page.getByRole("list", { name: "Steps in order" });
  await steps.getByRole("button", { name: /Choose who to meet/ }).click();
  const panel = page.getByRole("region", { name: "Selected step" });
  await expect(panel).toContainText("A person has to decide here");
  await expect(panel.getByRole("button", { name: "Take this step out" })).toHaveCount(0);

  await panel.getByLabel("First reminder after").selectOption("12");
  await panel.getByLabel("Add a step after this").selectOption("wait");
  await panel.getByRole("button", { name: "Add this step" }).click();
  await expect(page.getByText("Draft, 2 changes")).toBeVisible();
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(page.getByText("Draft, 1 change")).toBeVisible();

  await page.getByRole("button", { name: "Review changes" }).click();
  const review = page.getByRole("dialog", { name: "What will change in Hiring" });
  await expect(review).toContainText("remind after 12 hours");
  await review.getByRole("button", { name: "Make it live" }).click();
  await expect(page.getByRole("status")).toContainText("Your version 1 is live");
  await expect(page.getByText("Live, your version 1")).toBeVisible();
});

test("a workflow draft is still there after looking at another workflow", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Workflows");
  await page.getByRole("button", { name: /Choose who to meet/ }).click();
  await page.getByLabel("First reminder after").selectOption("12");
  await expect(page.getByText("Draft, 1 change")).toBeVisible();
  const tabs = page.getByRole("navigation", { name: "Workflows" });
  await tabs.getByRole("link", { name: "Exit" }).click();
  await expect(page.getByText(/^Live, /)).toBeVisible();
  await tabs.getByRole("link", { name: "Hiring" }).click();
  await expect(page.getByText("Draft, 1 change")).toBeVisible();
});

test("only an HR admin can make a workflow change live", async ({ page }) => {
  await signIn(page, "Rohan Das");
  await go(page, "Workflows");
  await page.getByRole("button", { name: /Choose who to meet/ }).click();
  await page.getByLabel("First reminder after").selectOption("48");
  await page.getByRole("button", { name: "Review changes" }).click();
  await expect(page.getByRole("dialog")).toContainText("An HR admin can make it live");
  await expect(page.getByRole("button", { name: "Make it live" })).toHaveCount(0);
});

test("the agents and company pages explain who does what", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Agents");
  await expect(page.getByRole("region", { name: "Folio" })).toContainText("What the job needs");
  await go(page, "Company");
  await expect(page.getByText("Tamarind Bay Overland Private Limited")).toBeVisible();
  await page.getByRole("button", { name: "Policies" }).click();
  await page.getByText("Notice period", { exact: false }).first().click();
  await page.getByRole("button", { name: "Who decides" }).click();
  await expect(page.getByRole("heading", { name: "Meera Nair" })).toBeVisible();
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("every page is reachable, and the inbox goes list, task, list", async ({ page }) => {
    await signIn(page, "Meera Nair");
    await page.getByRole("button", { name: "More" }).click();
    await page.getByRole("dialog").getByText("More pages").click();
    await page.getByRole("dialog").getByRole("link", { name: "Policies" }).click();
    await expect(page.getByRole("dialog")).toBeHidden();
    await expect(page.getByRole("heading", { name: "Policies" })).toBeVisible();
    await go(page, "Inbox");
    const detail = page.getByRole("region", { name: "Selected task" });
    await expect(detail).toBeHidden();
    await page.getByRole("region", { name: "Due soon" }).getByRole("link", { name: /Vivaan Reddy/ }).click();
    await expect(detail).toBeVisible();
    await page.getByRole("link", { name: "Onboarding", exact: true }).click();
    await expect(detail).toBeHidden();
  });

  test("no page scrolls sideways", async ({ page }) => {
    await signIn(page, "Meera Nair");
    for (const path of ["/", "/inbox", "/inbox?box=hiring", "/inbox?task=task-101", "/runs", "/runs/run-0030", "/runs/run-0027", "/insights", "/hires?add=1", "/employees", "/data-requests", "/policies", "/controls", "/audit", "/registry", "/chat", "/hiring", `/hiring/${APPLICANT}`, "/workflows", "/workflows?name=onboarding", "/agents", "/company"]) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await expect(page.locator(".animate-pulse")).toHaveCount(0);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflow, path).toBeLessThanOrEqual(0);
    }
  });
});

test("the Owner checks another system's files before importing them", async ({ page }) => {
  await signIn(page, "Nisha Bedi");
  await go(page, "Import people");
  await page.getByLabel("Files to import").setInputFiles({ name: "staff.csv", mimeType: "text/csv", buffer: Buffer.from("Emp ID\n") });
  await expect(page.getByRole("heading", { name: "Ready to import" })).toBeVisible();
  // The box stays closed until it is opened.
  await expect(page.getByText("Joining date is empty.")).toBeHidden();
  await page.getByRole("button", { name: /^Employees.*1 skipped/ }).click();
  await expect(page.getByText("Joining date is empty.")).toBeVisible();
  await page.getByText("4 of 5 columns matched").click();
  await page.getByLabel("What Blood Group holds").selectOption("department");
  await page.getByRole("button", { name: "Import now" }).click();
  await expect(page.getByText("Imported", { exact: true })).toBeVisible();
});

test("the Owner invites someone and takes their access away", async ({ page }) => {
  await signIn(page, "Nisha Bedi");
  await expect(page.getByRole("heading", { name: "Set up your company" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Inbox" })).toHaveCount(0);
  await go(page, "People with access");
  await page.getByRole("button", { name: "Invite someone" }).click();
  await page.getByLabel("Name").fill("Zoya Ali");
  await page.getByLabel("Work email").fill("zoya@tbo-demo.test");
  await page.getByRole("button", { name: "Create link" }).click();
  await expect(page.getByLabel("Sign-in link for Zoya Ali")).toHaveValue(/\/join\?token=/);
  await page.getByRole("button", { name: "Done" }).click();
  await page.getByRole("button", { name: "Remove Zoya Ali" }).click();
  await page.getByRole("button", { name: "Yes, remove" }).click();
  await expect(page.getByText("Zoya Ali")).toBeHidden();
});

test("a new joiner opens their link and sees only their own onboarding", async ({ page }) => {
  await page.goto("/join?token=demo");
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("heading", { name: "Welcome, Ira" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Send documents" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link")).toHaveCount(2);
});

test("HR takes a step out of a workflow, puts it back, and sees why other steps stay", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await page.goto("/workflows?name=onboarding");
  const steps = page.getByRole("list", { name: "Steps in order" });
  const panel = page.getByRole("region", { name: "Selected step" });
  await steps.getByRole("button", { name: /Compare the details/ }).click();
  await expect(panel).toContainText("This step stays.");
  await steps.getByRole("button", { name: /Write the welcome note/ }).click();
  await expect(panel).toContainText("first take out “Send the welcome note”");

  await steps.getByRole("button", { name: /Issue the access card/ }).click();
  await panel.getByRole("button", { name: "Take this step out" }).click();
  await panel.getByRole("button", { name: "Yes, take it out" }).click();
  await expect(page.getByText("Draft, 1 change")).toBeVisible();
  await panel.getByRole("button", { name: "Put this step back" }).click();
  await expect(page.getByText(/^Live, /)).toBeVisible();

  await panel.getByRole("button", { name: "Take this step out" }).click();
  await panel.getByRole("button", { name: "Yes, take it out" }).click();
  await page.getByRole("button", { name: "Review changes" }).click();
  const review = page.getByRole("dialog", { name: "What will change in Onboarding" });
  await expect(review).toContainText("Taken out: Issue the access card");
  await review.getByRole("button", { name: "Make it live" }).click();
  await expect(page.getByRole("status")).toContainText("is live");
  await expect(steps.getByRole("button", { name: /Issue the access card/ })).toHaveCount(0);
});

test("HR sees where each joining document stands, and a joiner accepts the policies", async ({ page }) => {
  await signIn(page, "Meera Nair");
  await go(page, "Employees");
  await page.getByRole("button", { name: "Show record for Aarav Mehta" }).click();
  const documents = page.getByRole("list", { name: "Documents" });
  await expect(documents.getByRole("listitem").filter({ hasText: "PAN card" })).toContainText("Verified");
  const opened = page.waitForEvent("popup");
  await documents.getByRole("button", { name: "Open PAN card" }).click();
  await opened;
  await page.goto("/runs/run-0029");
  await expect(page.getByRole("list", { name: "Documents" }).getByText("Needs a look")).toBeVisible();

  await page.goto("/acknowledge?token=one-time");
  const accept = page.getByRole("button", { name: "Accept the policies" });
  await expect(accept).toBeDisabled();
  for (const policy of ["Code of conduct", "Prevention of sexual harassment", "Using company IT"]) {
    await page.getByLabel(`I have read and accept: ${policy}`).check();
  }
  await accept.click();
  await expect(page.getByRole("heading", { name: "Thank you, that is recorded" })).toBeVisible();
});
