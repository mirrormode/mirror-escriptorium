/**
 * Scenario 13, smoke: every main page loads for the user who may open it,
 * with no server error and no error in the browser (see fixtures.ts).
 * The webpack entry point each page runs is in the comment after it.
 */
import { test, expect, authFile, seed, type Role } from "./fixtures";

const doc = seed.document.pk;
const part = seed.document.parts[0];
const project = seed.project.slug;

const pages: Record<Role | "anonymous", string[]> = {
    anonymous: [
        "/", // main
        "/login/",
        "/password_reset/",
        "/contributors/",
        "/credits/",
        "/contact/",
    ],
    owner: [
        "/projects/", // projectsList
        `/project/${project}/`, // projectDashboard
        `/project/${project}/edit/`,
        `/project/${project}/reports/`,
        `/document/${doc}/`, // documentDashboard
        `/document/${doc}/images/`, // imagesPage
        `/document/${doc}/part/${part}/edit/`, // editor
        `/document/${doc}/parts/edit/`, // editor
        `/document/${doc}/ontology-overview/`, // ontologyOverviewPage
        `/document/${doc}/reports/`,
        "/documents/tasks/", // docstasks
        "/models/",
        "/models/new/",
        "/training/", // modelTraining
        "/downloads/", // downloads
        "/quotas/",
        "/profile/",
        "/profile/apikey/",
        "/profile/files/",
        "/profile/teams/",
        "/profile/invitations/",
    ],
    // pages the new interface doesn't link to any more, for users who kept the old one
    legacy: [
        "/projects/create/",
        `/project/${project}/documents/`, // doclist
        `/project/${project}/document/create/`,
        `/document/${doc}/edit/`, // autocompleteFields
        `/document/${doc}/images/`,
        `/document/${doc}/part/${part}/edit/`, // editor
        `/document/${doc}/ontology/`,
        `/document/${doc}/models/`,
    ],
    collaborator: [`/document/${doc}/`, `/document/${doc}/part/${part}/edit/`],
    stranger: ["/projects/"],
    staff: ["/instance/status/", "/quotas/instance/", "/admin/"],
};

for (const [role, urls] of Object.entries(pages)) {
    test.describe(`as ${role}`, () => {
        if (role !== "anonymous") {
            test.use({ storageState: authFile(role as Role) });
        }
        for (const url of urls) {
            test(url, async ({ page }) => {
                const response = await page.goto(url);
                expect(response?.status()).toBe(200);
                // let the Vue apps mount and make their first API calls
                await page.waitForLoadState("networkidle");
                if (role !== "anonymous") {
                    await expect(page).not.toHaveURL(/\/login\//);
                }
            });
        }
    });
}

test.describe("as legacy", () => {
    test.use({ storageState: authFile("legacy") });

    // live notifications (task progress, alerts) of the old interface
    for (const url of [`/document/${doc}/part/${part}/edit/`, `/document/${doc}/models/`]) {
        test(`${url} opens the notification socket`, async ({ page }) => {
            const socket = page.waitForEvent("websocket", (ws) => ws.url().endsWith("/ws/notif/"));
            await page.goto(url);
            await socket;
        });
    }
});
