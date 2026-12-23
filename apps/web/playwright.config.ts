import { defineConfig } from "@playwright/test";

const WEB = "http://localhost:3411";
const API = "http://127.0.0.1:8411";
const python = process.platform === "win32" ? ".venv\\Scripts\\python.exe" : ".venv/bin/python";

// Uses its own ports, database and mail folder, so it never touches development data.
export default defineConfig({
  testDir: "e2e",
  outputDir: ".e2e/results",
  fullyParallel: true,
  workers: 2,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  forbidOnly: Boolean(process.env.CI),
  // On GitHub, also show each failure on the run's page, where it can be read without the log.
  reporter: process.env.CI ? [["list"], ["github"]] : "list",
  use: { baseURL: WEB, channel: "chrome", actionTimeout: 10_000, trace: "retain-on-failure" },
  webServer: [
    { command: `${python} ../../scripts/e2e_api.py`, cwd: "../api", url: `${API}/health`, timeout: 60_000 },
    {
      command: "npx next start --port 3411",
      url: `${WEB}/login`,
      timeout: 60_000,
      env: { ABP_API_URL: API },
    },
  ],
});
