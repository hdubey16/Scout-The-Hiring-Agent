import { defineConfig, devices } from "@playwright/test";

// The e2e server is the real FastAPI app serving the built frontend (dist/),
// with a fake LLM and fake Adzuna: no keys, no API calls. Run `npm run build` first.
export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:8765",
    trace: "retain-on-failure",
    ...devices["Desktop Chrome"],
    viewport: { width: 1280, height: 900 },
  },
  webServer: {
    command: "../.venv/bin/python ../backend/scripts/e2e_server.py --port 8765 --delay 0.15",
    url: "http://127.0.0.1:8765/api/health",
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
  },
});
