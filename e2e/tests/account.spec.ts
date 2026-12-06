/**
 * Scenario 1, account: log in and out, a wrong password, an invitation
 * accepted by signing up, and a password reset by mail.
 */
import { test, expect, linkInMail, seed, unique } from "./fixtures";
import type { Page } from "@playwright/test";

async function logIn(page: Page, username: string, password: string) {
    await page.goto("/login/");
    await page.getByPlaceholder("Username").fill(username);
    await page.getByPlaceholder("Password").fill(password);
    await page.getByRole("button", { name: "Sign In" }).click();
}

async function logOut(page: Page) {
    await page.getByRole("button", { name: "expand user profile menu" }).click();
    // a POST: Django 5 refuses a GET on the logout view
    const logout = page.waitForRequest((request) => new URL(request.url()).pathname === "/logout/");
    await page.getByRole("button", { name: /log ?out/i }).click();
    expect((await logout).method()).toBe("POST");
}

test("log in, then out", async ({ page }) => {
    await logIn(page, seed.users.stranger, seed.password);
    await expect(page).toHaveURL(/\/projects\/$/);

    await logOut(page);
    // logged out: a private page sends back to the login form
    await page.goto("/projects/");
    await expect(page).toHaveURL(/\/login\/\?next=\/projects\/$/);
});

test("a wrong password is refused", async ({ page }) => {
    await logIn(page, seed.users.stranger, "not-the-password");
    await expect(page).toHaveURL(/\/login\/$/);
    await expect(page.getByText(/username and password didn't match/i)).toBeVisible();
});

test.describe("an invited user", () => {
    test("signs up, logs in, then resets their password", async ({ pageAs }) => {
        const username = unique("invitee");
        const email = `${username}@example.com`;
        // not derived from the username: the password validators refuse that
        const password = "Quill-and-ink-42";

        // staff invites them
        const staff = await pageAs("staff");
        await staff.goto("/invite/");
        await staff.getByRole("textbox", { name: "Recipient email" }).fill(email);
        await staff.getByRole("textbox", { name: "Recipient first name" }).fill("Ada");
        await staff.getByRole("textbox", { name: "Recipient last name" }).fill("Invited");
        await staff.getByRole("button", { name: "Send" }).click();
        await expect(staff.getByText(/invitation/i).first()).toBeVisible();

        // the link in the mail opens the sign-up form, filled from the invitation
        const page = await pageAs();
        await page.goto(await linkInMail(email, /https?:\/\/[^\s"<>]+\/accept\/[\w-]+\//));
        // the form has placeholders but no labels: its fields go by name
        const field = (name: string) => page.locator(`input[name="${name}"]`);
        await expect(field("email")).toHaveValue(email);
        await expect(field("first_name")).toHaveValue("Ada");
        await field("username").fill(username);
        await field("password1").fill(password);
        await field("password2").fill(password);
        await page.getByRole("button", { name: "Signup" }).click();
        await expect(page).toHaveURL(/\/login\/$/);

        await logIn(page, username, password);
        await expect(page).toHaveURL(/\/projects\/$/);
        await logOut(page);

        // forgotten password: the mail's link sets a new one
        await page.goto("/password_reset/");
        await page.getByRole("textbox", { name: "Email address:" }).fill(email);
        await page.getByRole("button", { name: "Reset my password" }).click();
        await expect(page).toHaveURL(/\/password_reset\/done\/$/);
        await page.goto(await linkInMail(email, /https?:\/\/[^\s"<>]+\/reset\/[\w-]+\/[\w-]+\//));
        const newPassword = "Vellum-and-gall-77";
        await page.locator('input[name="new_password1"]').fill(newPassword);
        await page.locator('input[name="new_password2"]').fill(newPassword);
        await page.locator('input[name="new_password2"]').press("Enter");
        await expect(page).toHaveURL(/\/reset\/done\/$/);

        await logIn(page, username, password);
        await expect(page).toHaveURL(/\/login\/$/);
        await logIn(page, username, newPassword);
        await expect(page).toHaveURL(/\/projects\/$/);
    });
});
