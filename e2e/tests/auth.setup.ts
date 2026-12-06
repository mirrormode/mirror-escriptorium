import { test as setup, expect } from "@playwright/test";
import { authFile, seed, type Role } from "./fixtures";

// log every seeded user in once; the specs reuse their browser state
for (const role of Object.keys(seed.users) as Role[]) {
    setup(`log in as ${role}`, async ({ page }) => {
        await page.goto("/login/");
        await page.locator('input[name="username"]').fill(seed.users[role]);
        await page.locator('input[name="password"]').fill(seed.password);
        await page.getByRole("button", { name: "Sign In" }).click();
        await expect(page).toHaveURL(/\/projects\/$/);
        await page.context().storageState({ path: authFile(role) });
    });
}
