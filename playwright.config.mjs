import { defineConfig } from "@playwright/test";

const cert = process.env.RIM_TEST_CERT;
const protocol = cert ? "https" : "http";
const origin = `${protocol}://127.0.0.1:3421`;

export default defineConfig({
  testDir: "./tests/browser",
  outputDir: "./test-results/booking-regression",
  workers: 1,
  use: {
    baseURL: origin,
    ignoreHTTPSErrors: Boolean(cert),
    timezoneId: "America/Los_Angeles",
    launchOptions: { executablePath: process.env.PLAYWRIGHT_BROWSER_EXECUTABLE },
  },
  webServer: [
    { command: `"${process.env.RIM_TEST_PYTHON || "python"}" -B tests/browser/django_fixture.py`, port: 8421 },
    {
      command: "node tests/browser/frontend.mjs", port: 3421,
      env: {
        NODE_ENV: "production", NEXT_PUBLIC_BACKEND_ENABLED: "1", NEXT_PUBLIC_API_MODE: "server",
        NEXT_PUBLIC_API_BASE_URL: "/api", STAFF_APP_ORIGIN: origin,
        DJANGO_API_BASE_URL: `${protocol}://127.0.0.1:8421/api`,
        ...(cert && { NODE_EXTRA_CA_CERTS: cert }),
      },
    },
  ],
});
