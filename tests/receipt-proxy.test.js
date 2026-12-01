// @vitest-environment node
import { afterEach, expect, test, vi } from "vitest";

afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

test("the Next.js proof route forwards a readable multipart receipt to the private Django URL", async () => {
  vi.stubEnv("NEXT_PUBLIC_BACKEND_ENABLED", "1");
  vi.stubEnv("DJANGO_API_BASE_URL", "https://django.example.test/api");
  const { POST } = await import("@/app/api/[...path]/route");
  const path = ["payment-attempts", "attempt-17", "proof"];
  const bytes = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10, 0, 255, 128]);
  const body = new FormData();
  body.set("proof", new File([bytes], "receipt.png", { type: "image/png" }));
  body.set("reference", "WALLET-0017");
  const incoming = new Request("https://frontend.example.test/api/" + path.join("/"), {
    method: "POST", body, headers: { "X-Guest-Recovery": "guest-17" },
  });
  let upstream;
  vi.stubGlobal("fetch", async (url, init) => {
    upstream = new Request(url, init);
    return Response.json({ id: "saved-proof-17" });
  });
  const response = await POST(incoming, { params: Promise.resolve({ path }) });
  expect(await response.json()).toEqual({ id: "saved-proof-17" });
  expect(upstream.url).toBe("https://django.example.test/api/payment-attempts/attempt-17/proof");
  expect(upstream.method).toBe("POST");
  expect(upstream.headers.get("x-guest-recovery")).toBe("guest-17");
  expect(upstream.headers.get("content-type")).toBe(incoming.headers.get("content-type"));
  const fields = await upstream.formData();
  expect([...fields.keys()].sort()).toEqual(["proof", "reference"]);
  expect(fields.get("reference")).toBe("WALLET-0017");
  expect(fields.get("proof")).toMatchObject({ name: "receipt.png", type: "image/png" });
  expect(new Uint8Array(await fields.get("proof").arrayBuffer())).toEqual(bytes);
});
