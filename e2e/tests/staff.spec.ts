/**
 * Scenario 12, staff pages: the instance status reports every service up,
 * the quotas leaderboard lists, searches and sorts the users; other users
 * are kept out of both.
 */
import { test, expect, authFile, seed } from "./fixtures";

test.use({ storageState: authFile("staff") });

test("the instance status reports every service up", async ({ page }) => {
    await page.goto("/instance/status/");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(/Instance status\s+OK/);
    for (const service of ["database", "cache", "celery_broker", "migrations"]) {
        await expect(page.getByRole("row", { name: new RegExp(`^${service} ok`) })).toBeVisible();
    }
    // the e2e worker listens to every queue
    await expect(page.getByRole("row", { name: /^default ok \d+ \d+ [1-9]/ })).toBeVisible();
});

test("the quotas leaderboard lists, searches and sorts the users", async ({ page }) => {
    await page.goto("/quotas/instance/");
    await expect(page.getByRole("heading", { name: "Leaderboard" })).toBeVisible();
    const usernames = () => page.locator("table tbody tr td:nth-child(2)").allInnerTexts();
    expect(await usernames()).toEqual(expect.arrayContaining([seed.users.owner, seed.users.staff]));

    // sort by username, both ways
    await page.getByRole("link", { name: "Username" }).click();
    const sorted = await usernames();
    expect(sorted).toEqual([...sorted].sort());
    await page.getByRole("link", { name: "Username" }).click();
    expect(await usernames()).toEqual([...sorted].reverse());

    await page.getByRole("searchbox", { name: "Search users" }).fill(seed.users.owner);
    await page.getByRole("button", { name: "Search" }).click();
    expect(await usernames()).toEqual([seed.users.owner]);
});

test("the staff pages are closed to other users", async ({ pageAs }) => {
    const owner = await pageAs("owner");
    expect((await owner.goto("/instance/status/"))!.status()).toBe(403);
    await owner.goto("/quotas/instance/");
    await expect(owner).toHaveURL(/\/admin\/login\/\?next=\/quotas\/instance\//);
});
