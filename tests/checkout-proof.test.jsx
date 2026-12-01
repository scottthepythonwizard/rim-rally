import { afterEach, expect, test, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import PaymentStatus from "@/features/checkout/payment-status";
import { pendingProofStep } from "@/features/checkout/payment-contract";
import { PAYMENT_RECOVERY } from "@/services/payments/payment-operations";

const router = vi.hoisted(() => ({ replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));
vi.mock("@/features/checkout/receipt-image", () => ({ prepareReceipt: (file) => file }));
vi.mock("@/config/backend", () => ({ bookingApiAvailable: () => true, STAFF_API_AVAILABLE: true }));

afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); sessionStorage.clear(); });

for (const mode of ["http", "server"]) {
  test.each(["gcash", "maya", "qrph"])(mode + " checkout displays and retries proof for %s", async (method) => {
    vi.stubEnv("NEXT_PUBLIC_API_MODE", mode);
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "/api");
    const record = { id: "payment-1", key: "request-1", credential: "guest-1", method, holdId: "hold-1", amount: 40000, started: Date.now() };
    const attempt = { ...record, currency: "PHP", status: "pending", bookingStatus: "none", proofStatus: "not_submitted", payee: "Facility", account: "Test wallet", expiresAt: "2030-01-01T10:00:00Z", serverNow: "2030-01-01T09:00:00Z" };
    sessionStorage.setItem(PAYMENT_RECOVERY, JSON.stringify(record));
    let uploads = 0;
    let checkedAfterUpload = false;
    vi.stubGlobal("fetch", vi.fn(async (path, options) => {
      if (path.endsWith("/qr")) return new Response(new Blob());
      if (path.endsWith("/proof")) {
        expect(path).toBe("/api/payment-attempts/payment-1/proof");
        expect(options.headers["X-Guest-Recovery"]).toBe(record.credential);
        expect(options.body.get("reference")).toBe("TEST-123");
        uploads++;
        return uploads === 1 ? new Response("Request too large", { status: 413 }) : Response.json({ id: "stored-proof" });
      }
      if (uploads === 2) {
        checkedAfterUpload = true;
        return Response.json({ ...attempt, proofStatus: "submitted" });
      }
      return Response.json(attempt);
    }));
    render(<PaymentStatus record={record} />);
    const picker = await screen.findByLabelText(/PNG or JPEG/);
    expect(picker).toHaveAttribute("type", "file");
    fireEvent.change(picker, { target: { files: [new File(["test"], "receipt.png", { type: "image/png" })] } });
    const send = screen.getByRole("button", { name: "Upload payment proof" });
    fireEvent.change(screen.getByLabelText("Payment transaction reference"), { target: { value: "TEST-123" } });
    fireEvent.submit(send.form);
    expect(await screen.findByText(/Choose a smaller PNG/)).toBeVisible();
    expect(picker).toBeEnabled();
    fireEvent.submit(send.form);
    expect(await screen.findByRole("heading", { name: "Pending verification" })).toBeVisible();
    expect(checkedAfterUpload).toBe(true);
    expect(screen.queryByLabelText(/PNG or JPEG/)).toBeNull();
    expect(uploads).toBe(2);
  });
}

test("an existing proof needs no further instructions and an incomplete payment cannot invite a transfer", () => {
  expect(pendingProofStep({ id: "p", status: "pending", proofStatus: "submitted" })).toBe("review");
  expect(pendingProofStep({ id: "p", status: "pending" })).toBe("incomplete");
  expect(pendingProofStep({ id: "p", status: "pending", proofStatus: "not_submitted" })).toBe("incomplete");
  expect(pendingProofStep({ id: "p", status: "unknown" })).toBeNull();
});
