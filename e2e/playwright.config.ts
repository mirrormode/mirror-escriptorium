import { defineConfig, devices } from "@playwright/test";

const CI = !!process.env.CI;

export default defineConfig({
    testDir: "./tests",
    outputDir: "./results/artifacts",
    // the tests share one app and one database: each spec creates what it changes
    fullyParallel: false,
    workers: CI ? 2 : undefined,
    forbidOnly: CI,
    // a flaky test is a bug to fix, not to retry
    retries: 0,
    timeout: 60_000,
    expect: { timeout: 10_000 },
    reporter: CI
        ? [
              ["list"],
              ["junit", { outputFile: "results/junit.xml" }],
              ["html", { open: "never", outputFolder: "report" }],
          ]
        : [["list"], ["html", { open: "never", outputFolder: "report" }]],
    use: {
        // keep in step with fixtures.ts
        baseURL: process.env.E2E_BASE_URL ?? "http://localhost:8000",
        trace: "retain-on-failure",
        video: "retain-on-failure",
        screenshot: "only-on-failure",
    },
    projects: [
        { name: "setup", testMatch: /.*\.setup\.ts/ },
        {
            name: "chromium",
            use: { ...devices["Desktop Chrome"] },
            dependencies: ["setup"],
        },
    ],
});
