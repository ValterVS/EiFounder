import { defineConfig } from "@playwright/test";

const baseURL = process.env.PLAYWRIGHT_BASE_URL ?? "http://127.0.0.1:3000";
const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE;

export default defineConfig({
  testDir: "./e2e",
  reporter: process.env.GITHUB_ACTIONS ? [["list"], ["github"]] : "list",
  timeout: 60_000,
  retries: 0,
  workers: 2,
  use: {
    baseURL,
    browserName: "chromium",
    launchOptions: executablePath ? { executablePath } : undefined,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "desktop-1440", use: { viewport: { width: 1440, height: 1000 } } },
    { name: "mobile-390", use: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } },
    { name: "mobile-320", use: { viewport: { width: 320, height: 740 }, isMobile: true, hasTouch: true } },
  ],
  webServer: process.env.PLAYWRIGHT_MANAGED_SERVERS === "1" ? [
    {
      command: "uv run --locked uvicorn eifounder.main:app --host 127.0.0.1 --port 8100 --no-access-log --no-proxy-headers",
      cwd: "../backend",
      url: "http://127.0.0.1:8100/api/v1/health",
    },
    { command: "npm run start -- --hostname 127.0.0.1", url: `${baseURL}/api/v1/health` },
  ] : undefined,
});
