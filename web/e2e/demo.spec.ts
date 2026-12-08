import { expect, Page, test } from "@playwright/test";

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const chat = (p: Page) => p.getByTestId("chat");

async function sample(page: Page, label: RegExp) {
  await page.getByRole("button", { name: label }).click();
}
async function tap(page: Page, title: string) {
  await chat(page).getByRole("button", { name: title, exact: true }).last().click();
}

test("7-step demo script (DEMO_MODE=offline)", async ({ page, request }) => {
  expect((await request.post(`${API}/demo/reset`)).ok()).toBeTruthy();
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
