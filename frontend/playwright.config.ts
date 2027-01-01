import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: 0,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:8124",
    trace: "on-first-retry",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    {
      name: "mobile",
      use: {
        browserName: "chromium",
        viewport: { width: 390, height: 844 },
        isMobile: true,
        hasTouch: true,
        userAgent:
          "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
      },
    },
  ],
  webServer: {
    command:
      "rm -f /tmp/voiceops-test/data.db && NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 LOCAL_INDEX=true DATABASE_PATH=/tmp/voiceops-test/data.db PORT=8124 /home/hatch/workspace/voiceledger/.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8124",
    url: "http://127.0.0.1:8124/api/health",
    reuseExistingServer: false,
    timeout: 60000,
    cwd: "/home/hatch/workspace/voiceops",
  },
});
