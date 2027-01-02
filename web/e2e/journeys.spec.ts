import { expect, test, type Browser, type Page } from "@playwright/test";

// Whole journeys through the screens against a real API with offline AI (see live.spec.ts for setup).
// They create their own people, so they can run again on the same database.
test.skip(!process.env.NEXT_PUBLIC_RELAY_API_URL, "needs a running API");
test.setTimeout(180_000);
test.use({ actionTimeout: 12_000 });

const PDF = { mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n% synthetic test document\n%%EOF") };

/** A window of their own for each person, signed in. */
async function as(browser: Browser, name: string): Promise<Page> {
  const page = await (await browser.newContext()).newPage();
  await page.goto("/login");
  await page.getByRole("button", { name: `Sign in as ${name}` }).click();
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Home" })).toBeVisible();
  return page;
}

/** Open the newest inbox task about `who` from its box, and return its panel. */
async function task(page: Page, box: string, who: string, title: string | RegExp) {
  await page.goto(`/inbox?box=${box}`);
  const group = page.getByRole("region", { name: "Yours to decide" }).locator("div").filter({ has: page.getByRole("heading", { name: title }) });
  await group.getByRole("link").filter({ hasText: who }).last().click({ timeout: 45_000 });
  const panel = page.getByRole("region", { name: "Selected task" });
  await expect(panel.getByRole("heading", { level: 1 })).toHaveText(title);
  return panel;
}

async function decide(page: Page, label: string, reason?: string) {
  const panel = page.getByRole("region", { name: "Selected task" });
  await panel.getByRole("button", { name: label, exact: false }).first().click();
  if (reason) await panel.getByLabel(/^Reason/).fill(reason);
  await panel.getByRole("button", { name: `Record decision: ${label}` }).click();
  await expect(page.getByText("Decision recorded.")).toBeVisible();
}

test("a person is set up correctly after a bad start, and everything is closed when they leave", async ({ browser }) => {
  const suffix = Date.now().toString(36).replace(/[^a-z]/g, "x");
  const who = `Zoya ${suffix[0].toUpperCase()}${suffix.slice(1)}`;
  const hr = await as(browser, "Asha");
  await hr.goto("/hires?add=1");
  await hr.getByLabel("Full name").fill(who);
  await hr.getByLabel("Personal email").fill(`${suffix}@relay.test`);
  await hr.getByLabel("Role", { exact: true }).fill("Director");
  const reportsTo = hr.getByLabel("Reports to");
  await reportsTo.selectOption({ index: 1 });
  const manager = (await reportsTo.locator("option:checked").innerText()).split(",")[0].trim();
  await hr.getByLabel("Grade").selectOption("G5");
  await hr.getByLabel("Joining date").fill(new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 10));
  await hr.getByLabel("Annual pay in INR").fill("4200000");
  await hr.getByRole("button", { name: "Send for approval" }).click();
  await expect(hr.getByText(who)).toBeVisible();

  const approver = await as(browser, "Neel");
  await task(approver, "hiring", who, `Approve the offer for ${who}`);
  await decide(approver, "Approve");
  await expect(approver.getByText("HR can start onboarding now.")).toBeVisible();

  await hr.reload();
  await hr.getByRole("button", { name: `Start onboarding for ${who}` }).click();
  const row = hr.getByRole("listitem").filter({ hasText: who });
  await expect(row.getByText("Onboarding started")).toBeVisible();
  const openJoiner = async () => {
    await hr.goto("/hires");
    await hr.getByRole("button", { name: `New link for ${who}` }).click();
    const joiner = await (await browser.newContext()).newPage();
    await joiner.goto((await row.getByRole("link", { name: /upload\?token=/ }).getAttribute("href")) as string);
    return joiner;
  };

  // Consent to salary is left out on purpose.
  let joiner = await openJoiner();
  for (const label of ["PAN card", "Aadhaar card", "Cancelled cheque or bank statement"]) {
    await joiner.getByLabel(label).setInputFiles({ name: "document.pdf", ...PDF });
  }
  await joiner.getByLabel(/Verify my identity/).check();
  await joiner.getByRole("button", { name: "Send my documents" }).click();
  await expect(joiner.getByText("Thank you, we have your documents")).toBeVisible();

  let panel = await task(hr, "onboarding", who, "The joiner has not given everything needed");
  await expect(panel.getByText("Consent to set up their salary").first()).toBeVisible();
  await expect(panel.getByRole("button", { name: "Go on without it" })).toHaveCount(0);
  await decide(hr, "Ask the joiner again", "They need to agree to this");
  await expect(hr.getByText(/Waiting, nobody has to act/)).toBeVisible();

  joiner = await openJoiner();
  await expect(joiner.getByText("We still need")).toBeVisible();
  await joiner.getByLabel("PAN card").setInputFiles({ name: "document.pdf", ...PDF });
  await joiner.getByLabel(/Verify my identity/).check();
  await joiner.getByLabel(/Set up my salary/).check();
  await joiner.getByRole("button", { name: "Send my documents" }).click();
  await expect(joiner.getByText("Thank you, we have your documents")).toBeVisible();

  await task(hr, "onboarding", who, "The documents could not be read with confidence");
  await decide(hr, "I have checked them", "Opened all three");
  panel = await task(hr, "onboarding", who, "Check the joiner's details");
  await panel.getByRole("button", { name: "Accept and go on" }).click();
  await panel.getByLabel(/^Reason/).fill("Typed from the documents");
  await expect(panel.getByRole("button", { name: "Record decision: Accept and go on" })).toBeDisabled();
  await panel.getByLabel("PAN number").fill(`ABCP${suffix[0].toUpperCase()}1234F`);
  await panel.getByLabel("Bank account number").fill("123456789012");
  await panel.getByLabel("Bank IFSC code").fill("HDFC0001234");
  await panel.getByLabel("Last four digits of Aadhaar").fill("4321");
  await panel.getByLabel("Date of birth").fill("1994-05-06");
  await panel.getByRole("button", { name: "Record decision: Accept and go on" }).click();
  await expect(hr.getByText("Decision recorded.")).toBeVisible();

  const spend = await as(browser, "Ira");
  panel = await task(spend, "onboarding", who, "Approve a laptop above the normal limit");
  await expect(panel.getByText(/₹/).first()).toBeVisible();
  await panel.getByRole("button", { name: "Refuse" }).click();
  await expect(panel.getByRole("button", { name: "Record decision: Refuse" })).toBeDisabled(); // say why
  await panel.getByLabel(/^Reason/).fill("Over budget");
  await panel.getByRole("button", { name: "Record decision: Refuse" }).click();
  await expect(spend.getByText("This joiner has no laptop yet").first()).toBeVisible();

  const it = await as(browser, "IT Ops");
  panel = await task(it, "onboarding", who, "This joiner has no laptop yet");
  await panel.getByRole("button", { name: "Choose another laptop" }).click();
  const laptops = panel.getByLabel("Laptop", { exact: true });
  await laptops.selectOption({ index: 1 });
  await panel.getByLabel(/^Reason/).fill("A cheaper one");
  await panel.getByRole("button", { name: "Record decision: Choose another laptop" }).click();
  await expect(it.getByText("Decision recorded.")).toBeVisible();

  await expect(async () => {
    joiner = await openJoiner();
    await expect(joiner.getByRole("heading", { name: "Our policies" })).toBeVisible({ timeout: 3_000 });
  }).toPass({ timeout: 60_000 });
  const accept = joiner.getByRole("button", { name: "Accept the policies" });
  await expect(accept).toBeDisabled();
  for (const box of await joiner.getByRole("checkbox").all()) await box.check();
  await accept.click();
  await expect(joiner.getByText("Thank you, you are all set")).toBeVisible();

  await hr.goto("/hires");
  await row.getByRole("link", { name: "Follow onboarding" }).click();
  const evaluation = hr.getByRole("region", { name: "Evaluation" });
  await expect(evaluation.getByText("Result confirmed").first()).toBeVisible({ timeout: 45_000 });

  // They resign. Access ends at 6 pm on the last day, so the letter is dated yesterday.
  const code = await hr.evaluate(async ([api, name]) => {
    const post = (path: string, body: object, token = "") =>
      fetch(`${api}/api/v1${path}`, { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify(body) });
    const { token } = await (await post("/auth/demo-login", { email: "hr.ops@relay.test" })).json();
    const everyone = await (await fetch(`${api}/api/v1/employees`, { headers: { Authorization: `Bearer ${token}` } })).json();
    const employee_code = everyone.find((one: { full_name: string }) => one.full_name === name).employee_code;
    const day = new Date(Date.now() - 864e5).toISOString().slice(0, 10);
    await post("/events", {
      event: "employment.resignation.submitted",
      subject_id: employee_code,
      payload: { employee_code, resignation_date: day, requested_last_day: day, reason: "Moving city", buyout_requested: true, subject_label: name },
    }, token);
    return employee_code as string;
  }, [process.env.NEXT_PUBLIC_RELAY_API_URL as string, who]);

  const boss = await as(browser, manager);
  panel = await task(boss, "leaving", who, "Accept this resignation");
  await expect(panel.getByText("Moving city")).toBeVisible();
  await panel.getByRole("button", { name: "Accept the resignation" }).click();
  await panel.getByLabel("Buyout of the notice period agreed").check();
  await panel.getByRole("button", { name: "Record decision: Accept the resignation" }).click();
  await expect(boss.getByText("Decision recorded.")).toBeVisible();

  const finance = await as(browser, "Mohan");
  panel = await task(finance, "other", who, "Sign off this final settlement");
  await panel.getByRole("button", { name: "Show encrypted details" }).click();
  await expect(panel.getByText(/₹|Unused leave amount/).first()).toBeVisible();
  await decide(finance, "Sign off");
  await expect(finance.getByText("All done")).toBeVisible({ timeout: 30_000 });
  await hr.goto("/employees");
  await expect(hr.locator("div").filter({ hasText: code }).filter({ hasText: who }).last().getByText("Exited")).toBeVisible();
});

test("a person who asks for their data can open it", async ({ browser }) => {
  const neha = await as(browser, "Neha");
  await neha.goto("/data-requests");
  await neha.getByRole("button", { name: "See my data" }).click();
  await neha.getByRole("button", { name: /Open the copy/ }).first().click({ timeout: 30_000 });
  await expect(neha.getByText(/neha\.singh@relay\.test/)).toBeVisible();
});

test("a correction is made once it is approved, and the value is shown only on request", async ({ browser }) => {
  const phone = `98${String(Date.now()).slice(-8)}`;
  const neha = await as(browser, "Neha");
  await neha.goto("/data-requests");
  await neha.getByLabel("Which detail is wrong (for a correction)").selectOption("phone");
  const send = neha.getByRole("button", { name: "Correct my data" });
  await expect(send).toBeDisabled();
  await neha.getByLabel("What it should be").fill(phone);
  await send.click();
  await expect(neha.getByText("Request raised.")).toBeVisible();

  const hr = await as(browser, "Asha");
  const panel = await task(hr, "data_request", "Neha", "Decide on a correction to someone's data");
  await expect(panel.getByText(phone)).toHaveCount(0);
  await panel.getByRole("button", { name: "Show encrypted details" }).click();
  await expect(panel.getByText(phone)).toBeVisible();
  await decide(hr, "Approve the correction");
  await expect(hr.getByText("All done")).toBeVisible({ timeout: 20_000 });
  await neha.reload();
  await expect(neha.getByRole("row").filter({ hasText: "Correction" }).first()).toContainText("Completed");
});
