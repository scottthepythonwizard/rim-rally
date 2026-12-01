import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";

async function manualCourt(page) {
  await page.goto("/book/rim-and-rally");
  await page.getByRole("button", { name: "Tomorrow", exact: true }).click();
  await page.locator('[data-testid^="slot-"]:visible:not(:disabled)').first().click();
  await page.getByRole("button", { name: "Enter guest details" }).click();
}

async function showInstructions(page, method) {
  await page.getByLabel(/Full name/).fill("Checkout Test");
  await page.getByLabel(/Email address/).fill(`guest-${randomUUID()}@example.test`);
  await page.getByLabel(/Philippine mobile number/).fill("09171234567");
  await page.getByRole("button", { name: "Review reservation" }).click();
  await page.getByRole("radio", { name: new RegExp(method, "i") }).check();
  await page.getByRole("button", { name: "Continue to payment" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("heading")).toContainText(new RegExp(method, "i"));
  if (method !== "qrph") await dialog.getByLabel("Wallet mobile number").fill("09171234567");
  const [created, qr] = await Promise.all([
    page.waitForResponse(r => r.url().endsWith("/api/payment-attempts") && r.request().method() === "POST"),
    page.waitForResponse(r => r.url().endsWith("/qr")),
    dialog.getByRole("button", { name: "Show payment instructions" }).click(),
  ]);
  expect(created.status()).toBe(201);
  const attempt = await created.json();
  expect(attempt).toMatchObject({ method, status: "pending", proofStatus: "not_submitted" });
  const path = `/api/payment-attempts/${attempt.id}`;
  expect(new URL(qr.url()).pathname).toBe(path + "/qr");
  const credential = await created.request().headerValue("x-guest-recovery");
  expect(credential).toBeTruthy();
  expect(await qr.request().headerValue("x-guest-recovery")).toBe(credential);
  expect(qr.status()).toBe(200);
  expect(qr.headers()["content-type"]).toBe("image/png");
  return { path, credential };
}

for (const method of ["gcash", "maya", "qrph"]) {
  test(`fresh ${method} checkout shows payment instructions and the receipt picker`, async ({ page }) => {
    await manualCourt(page);
    await showInstructions(page, method);
    await expect(page.getByRole("heading", { name: "Submit payment proof" })).toBeVisible();
    await expect(page.getByText("₱400", { exact: true })).toBeVisible();
    await expect(page.getByText(/Payee: TEST ONLY - DO NOT PAY · Account: NO REAL TRANSFERS/)).toBeVisible();
    const qr = page.getByRole("img", { name: "Facility payment QR" });
    await expect.poll(() => qr.evaluate(image => image.naturalWidth)).toBe(300);
    await expect(page.getByLabel("PNG or JPEG receipt")).toHaveAttribute("type", "file");
    await expect(page.getByLabel("Payment transaction reference")).toBeEditable();
  });

  test(`${method} receipt reaches Django and checkout re-reads its review state`, async ({ page }) => {
    await manualCourt(page);
    const { path, credential } = await showInstructions(page, method);
    const reference = `TEST-${randomUUID()}`;
    const receipt = await createReceipt(page, reference);
    await page.getByLabel("PNG or JPEG receipt").setInputFiles(receipt);
    await page.getByLabel("Payment transaction reference").fill(reference);
    // Freeze the poll timer: submission itself must fetch the verified state.
    await page.clock.install();
    await page.clock.pauseAt(new Date(Date.now() + 250));
    const [uploaded, refreshed] = await Promise.all([
      page.waitForResponse(r => new URL(r.url()).pathname === path + "/proof" && r.request().method() === "POST"),
      page.waitForResponse(r => new URL(r.url()).pathname === path && r.request().method() === "GET"),
      page.getByRole("button", { name: "Upload payment proof" }).click(),
    ]);
    expect(await uploaded.request().headerValue("content-type")).toMatch(/^multipart\/form-data;.*boundary=/i);
    expect(await uploaded.request().headerValue("x-guest-recovery")).toBe(credential);
    expect(uploaded.status()).toBe(200);
    expect(await uploaded.json()).toMatchObject({ id: expect.any(String) });
    expect(await refreshed.json()).toMatchObject({ method, proofStatus: "submitted" });
    await expect(page.getByRole("heading", { name: "Pending verification" })).toBeVisible();
    await page.reload();
    await expect(page.getByRole("heading", { name: "Pending verification" })).toBeVisible();
    await expect(page.getByLabel("PNG or JPEG receipt")).toHaveCount(0);
  });
}

async function createReceipt(page, label) {
  const png = await page.evaluate(text => {
    const canvas = document.createElement("canvas");
    canvas.width = 400;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, 400, 150);
    ctx.fillStyle = "black";
    ctx.fillText(text, 8, 30);
    return canvas.toDataURL("image/png").split(",")[1];
  }, label);
  return { name: "receipt.png", mimeType: "image/png", buffer: Buffer.from(png, "base64") };
}

test("unsupported receipt files leave the payment eligible for retry", async ({ page }) => {
  await manualCourt(page);
  const { path } = await showInstructions(page, "gcash");
  const uploads = [];
  page.on("request", request => { if (new URL(request.url()).pathname === path + "/proof") uploads.push(request); });
  const picker = page.getByLabel("PNG or JPEG receipt");
  await page.getByLabel("Payment transaction reference").fill("TEST-REFERENCE");
  for (const [name, mimeType, signature] of [
    ["receipt.pdf", "application/pdf", "%PDF-1.7"],
    ["receipt.webp", "image/webp", "RIFF....WEBP"],
    ["damaged.png", "image/png", "\x89PNG\r\n\x1a\n"],
  ]) {
    await picker.setInputFiles({ name, mimeType, buffer: Buffer.from(signature, "latin1") });
    await page.getByRole("button", { name: "Upload payment proof" }).click();
    await expect(page.getByRole("alert")).toContainText(name === "damaged.png" ? "could not be opened" : "PDF and WebP");
  }
  expect(uploads).toHaveLength(0);
  await expect(picker).toBeEnabled();
});
