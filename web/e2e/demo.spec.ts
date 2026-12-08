import { APIRequestContext, expect, Page, test } from "@playwright/test";

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const chat = (p: Page) => p.getByTestId("chat");

async function sample(page: Page, label: RegExp) {
  await page.getByRole("button", { name: label }).click();
}
async function tap(page: Page, title: string) {
  await chat(page).getByRole("button", { name: title, exact: true }).last().click();
}
async function resetDemo(request: APIRequestContext) {
  // Only the demo shop (or its CA) may reset the demo; a fresh database may be seeded without a login.
  const r = await request.post(`${API}/auth/login`, { data: { name: "Gupta Hardware & Cement", password: "gupta123" } });
  const headers = r.ok() ? { Authorization: `Bearer ${(await r.json()).token}` } : undefined;
  expect((await request.post(`${API}/demo/reset`, { headers })).ok()).toBeTruthy();
}

test("7-step demo script (DEMO_MODE=offline)", async ({ page, request }) => {
  await resetDemo(request);
  await page.goto("/login"); // demo business login
  await page.getByLabel("Store / business name").fill("Gupta Hardware & Cement");
  await page.getByLabel("Password").fill("gupta123");
  await page.getByRole("button", { name: "Log in", exact: true }).last().click();
  await page.waitForURL("**/simulator");

  // 1. voice note -> confirmation card
  await sample(page, /Sharma ji ko 40 bori/);
  await expect(chat(page)).toContainText("Logged: Sale to Sharma Traders");
  await expect(chat(page)).toContainText("Total ₹18,000.00");

  // 2. cement billed at 28% after GST 2.0 -> rate mismatch citing 9/2025 -> one-tap fix
  await sample(page, /F1: Cement billed at 28%/);
  await expect(chat(page)).toContainText("Billed 28% but HSN 2523");
  await tap(page, "Fix to 18%");
  await expect(chat(page)).toContainText("Purchase from Punjab Cement Agencies");

  // 3. invalid GSTIN + duplicate -> both caught
  await sample(page, /F2,F3/);
  await expect(chat(page)).toContainText("checksum failed");
  await expect(chat(page)).toContainText("already in the books");
  await tap(page, "Discard duplicate");
  await expect(chat(page)).toContainText("Discarded bill BPF/2026/118");

  // 4. inter-state billed CGST+SGST -> corrected to IGST
  await sample(page, /F4: Inter-state/);
  await expect(chat(page)).toContainText("so tax must be IGST");
  await tap(page, "Change to IGST");
  await expect(chat(page)).toContainText("IGST ₹10,260.00");

  // 5. weekly IMS digest -> approve nudges -> graph resumes -> reminders sent
  await page.getByTestId("digest").click();
  await expect(chat(page)).toContainText("₹6,840 ITC at risk from 2 suppliers");
  await tap(page, "Send reminders");
  await expect(page.getByTestId("msg-supplier")).toHaveCount(2);
  await expect(chat(page)).toContainText("Reminders sent to Ludhiana Paint House, Jalandhar Hand Tools Co");

  // 6. smudged handwritten receipt -> one clarify question with buttons
  await sample(page, /F5: Smudged/);
  await expect(chat(page)).toContainText("couldn't read the total amount");
  await tap(page, "₹4,720.00");
  await expect(chat(page)).toContainText("Purchase from Amritsar Hardware Mart");

  // 7. CA portal -> approve period close -> GSTR-1/3B + net payable + parity green
  await page.goto("/returns");
  await page.getByTestId("prepare").click();
  await expect(page.getByTestId("parity")).toContainText("Green");
  await expect(page.getByTestId("net-payable")).toContainText("₹");
  await page.getByTestId("approve-close").click();
  await expect(page.getByTestId("return-status")).toContainText("SUBMITTED");
  await expect(page.getByTestId("return-status")).toContainText("ARN AA03");
});

test("the API refuses calls without a login", async ({ request }) => {
  expect((await request.get(`${API}/businesses/1/ledger`)).status()).toBe(401);
  expect((await request.post(`${API}/demo/reset`)).status()).toBe(401);
});

test("a shop without a GSTIN signs up and sees trade totals, not GST", async ({ page, request }) => {
  await resetDemo(request);
  await page.goto("/login");
  await page.getByRole("button", { name: "Create account", exact: true }).first().click();
  await page.getByLabel("Business name").fill("Chhota Kirana");
  await page.getByLabel("Password (6+ characters)").fill("secret123");
  await page.getByLabel("Your WhatsApp number").fill("+919800000077");
  await page.getByRole("button", { name: /Retail shop/ }).click();
  await page.getByRole("button", { name: "General store / Kirana" }).click();
  await page.getByRole("button", { name: "Not registered" }).click();
  await page.getByLabel("State").selectOption("03");
  await page.getByLabel(/turnover/).fill("900000");
  await page.getByRole("button", { name: "Create account", exact: true }).last().click();
  await page.waitForURL("**/simulator");
  await page.getByRole("link", { name: "Overview" }).click();
  await expect(page.getByRole("heading", { name: "Chhota Kirana" })).toBeVisible();
  await expect(page.getByText("Not GST-registered", { exact: false }).first()).toBeVisible();
  await expect(page.getByText("Turnover vs ₹20 lakh limit")).toBeVisible();
});

test("a CA logs in, sees the practice and opens a client", async ({ page, request }) => {
  await resetDemo(request);
  await page.goto("/login");
  await page.getByRole("button", { name: "I'm a CA" }).click();
  await page.getByLabel("Email").fill("ritu.malhotra@example.com");
  await page.getByLabel("Password").fill("ritu123");
  await page.getByRole("button", { name: "Log in as CA" }).click();
  await page.waitForURL("**/clients");
  await expect(page.getByTestId("clients")).toContainText("Gupta Hardware & Cement");
  await page.getByTestId("clients").getByRole("button", { name: "Open" }).first().click();
  await page.waitForURL("**/dashboard");
  await expect(page.getByRole("heading", { name: "Gupta Hardware & Cement" })).toBeVisible();
  await expect(page.getByText("CA view · CA Ritu Malhotra")).toBeVisible();
});
