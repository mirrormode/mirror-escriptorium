/**
 * Scenario 9, sharing and permissions: share a document with a user and
 * with a team, and a project with a user, who then see and edit them,
 * while others get nothing; run a team: create, invite, accept, transfer
 * ownership, leave.
 */
import { test, expect, api, authFile, linkInMail, newDocument, seed, unique } from "./fixtures";
import type { Page } from "@playwright/test";

test.use({ storageState: authFile("owner") });

const email = (role: "collaborator" | "stranger") => `${seed.users[role]}@example.com`;

/** Share a document or a project (the URL of its dashboard) from the
 * dashboard's Groups & Users panel. */
async function share(page: Page, dashboard: string, field: "Add group" | "Add user", name: string) {
    await page.goto(dashboard);
    await page.getByRole("button", { name: "Open the Groups & Users panel" }).click();
    await page.getByRole("button", { name: "Add Group or User" }).click();
    await page.locator(`input[aria-label="${field}"]`).fill(name);
    // a team is picked from the list; a user's name is typed in full
    if (field === "Add group") {
        await page.locator(".escr-autocomplete-options").getByText(name, { exact: true }).click();
    }
    await page.getByRole("button", { name: "Submit", exact: true }).click();
}

/** What `as` gets for a document, on its page and through the API. */
async function access(as: Page, documentId: number) {
    const pageStatus = (await as.goto(`/document/${documentId}/`))!.status();
    const apiStatus = (await as.request.get(`/api/documents/${documentId}/`)).status();
    return { page: pageStatus, api: apiStatus };
}

test("share a document with a user: they see and edit it, a stranger does not", async ({ page, pageAs }) => {
    const shared = await newDocument(page);
    const notShared = await newDocument(page);
    await share(page, `/document/${shared}/`, "Add user", seed.users.stranger);
    await expect.poll(async () => (await api(page).get(`/api/documents/${shared}/`)).shared_with_users.length).toBe(1);

    const stranger = await pageAs("stranger");
    expect(await access(stranger, shared)).toEqual({ page: 200, api: 200 });
    await api(stranger).patch(`/api/documents/${shared}/`, { name: "Renamed by a collaborator" });
    expect((await api(page).get(`/api/documents/${shared}/`)).name).toBe("Renamed by a collaborator");

    // the other document stays out of reach
    const denied = await access(stranger, notShared);
    expect([403, 404]).toContain(denied.page);
    expect([403, 404]).toContain(denied.api);
});

test("share a project with a user: they see its documents", async ({ page, pageAs }) => {
    const project = await api(page).post("/api/projects/", { name: unique("Project") });
    const documentId = (
        await api(page).post("/api/documents/", {
            name: unique("Document"),
            project: project.slug,
            main_script: "Latin",
            read_direction: "ltr",
            line_offset: 0,
        })
    ).pk;
    const stranger = await pageAs("stranger");
    expect([403, 404]).toContain((await stranger.goto(`/project/${project.slug}/`))!.status());

    await share(page, `/project/${project.slug}/`, "Add user", seed.users.stranger);
    await expect.poll(async () => (await stranger.goto(`/project/${project.slug}/`))!.status()).toBe(200);
    expect(await access(stranger, documentId)).toEqual({ page: 200, api: 200 });
});

test("run a team and share a document with it", async ({ page, pageAs }) => {
    const team = unique("Scribes");
    const collaborator = await pageAs("collaborator");

    // create it
    await page.goto("/profile/teams/");
    await page.getByRole("textbox", { name: "Name" }).fill(team);
    await page.getByRole("button", { name: "Create" }).click();
    await page.getByRole("link", { name: `${team} (owner)` }).click();
    const teamUrl = new URL(page.url()).pathname;

    // invite the collaborator, who accepts from the mail
    await page.getByRole("textbox", { name: "Email or username." }).fill(seed.users.collaborator);
    await page.getByRole("button", { name: "Send invitation" }).click();
    await expect(page.getByText("User successfully invited to the team.")).toBeVisible();
    await collaborator.goto(await linkInMail(email("collaborator"), /https?:\/\/\S+\/accept\/group\/\w+\//, team));
    await collaborator.goto("/profile/teams/");
    await expect(collaborator.getByRole("row", { name: new RegExp(`^${team} Owned by ${seed.users.owner}`) })).toBeVisible();

    // a document shared with the team opens for its members
    const documentId = await newDocument(page);
    expect([403, 404]).toContain((await access(collaborator, documentId)).api);
    await share(page, `/document/${documentId}/`, "Add group", team);
    await expect.poll(async () => (await access(collaborator, documentId)).api).toBe(200);

    // hand the team over, then leave it
    await page.goto(teamUrl);
    await page.getByRole("row", { name: new RegExp(seed.users.collaborator) }).getByRole("button", { name: "Transfer ownership" }).click();
    await page.goto("/profile/teams/");
    await page.getByRole("row", { name: new RegExp(`^${team} Owned by ${seed.users.collaborator}`) }).getByRole("button", { name: "Leave" }).click();
    await expect(page.getByRole("row", { name: new RegExp(`^${team}`) })).toHaveCount(0);
    await collaborator.goto("/profile/teams/");
    await expect(collaborator.getByRole("link", { name: `${team} (owner)` })).toBeVisible();
});
