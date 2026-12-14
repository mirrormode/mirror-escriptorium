/**
 * Scenario 2, projects and documents: create a project, then a document in
 * it with its script, read direction and metadata; edit it; delete it.
 * (The new interface deletes a document; archiving is the legacy one's.)
 */
import { test, expect, authFile, unique } from "./fixtures";
import type { Page } from "@playwright/test";

test.use({ storageState: authFile("owner") });

/** The menu next to the document's title. */
async function documentMenu(page: Page, item: string) {
    await page.getByRole("button", { name: "Document menu" }).click();
    await page.getByRole("button", { name: item, exact: true }).or(page.getByText(item, { exact: true })).first().click();
}

test("create a project and a document, edit it, delete it", async ({ page }) => {
    const projectName = unique("Project");
    await page.goto("/projects/");
    await page.getByRole("button", { name: "Create New" }).click();
    await page.getByRole("textbox", { name: "Name" }).fill(projectName);
    await page.getByRole("button", { name: "Create", exact: true }).click();
    // it opens the new project
    await expect(page.getByRole("heading", { level: 1, name: projectName })).toBeVisible();

    // and lists it
    await page.goto("/projects/");
    await page.getByRole("link", { name: projectName }).click();
    await expect(page.getByRole("heading", { level: 1, name: projectName })).toBeVisible();

    const documentName = unique("Document");
    await page.getByRole("button", { name: "Create New" }).click();
    await page.getByRole("textbox", { name: "Name" }).fill(documentName);
    // a right-to-left script sets the read direction
    await page.getByRole("combobox", { name: "Script", exact: true }).selectOption({ label: "Arabic" });
    await expect(page.getByRole("combobox", { name: "Read Direction" })).toHaveValue("rtl");
    await page.getByRole("combobox", { name: "Line Position" }).selectOption({ label: "Topline" });
    await page.getByRole("button", { name: "Add New" }).click();
    await page.getByRole("textbox", { name: "Key" }).fill("shelfmark");
    await page.getByRole("textbox", { name: "Value" }).fill("Ms. 42");
    await page.getByRole("button", { name: "Create", exact: true }).click();

    // it opens the new document
    await expect(page).toHaveURL(/\/document\/\d+\/$/);
    const documentId = page.url().match(/\/document\/(\d+)\//)![1];
    await expect(page.getByRole("heading", { level: 1, name: documentName })).toBeVisible();
    await expect(page.getByText("Main script: Arabic")).toBeVisible();

    // and the project lists it
    await page.getByRole("link", { name: projectName }).click();
    await expect(page.getByRole("link", { name: documentName })).toBeVisible();
    await page.getByRole("link", { name: documentName }).click();
    await expect(page.getByRole("heading", { level: 1, name: documentName })).toBeVisible();

    // what was saved
    const api = `/api/documents/${documentId}/`;
    const saved = await (await page.request.get(api)).json();
    expect(saved).toMatchObject({
        name: documentName,
        main_script: "Arabic",
        read_direction: "rtl",
        line_offset: 1,
    });
    const metadata = await (await page.request.get(`${api}metadata/`)).json();
    expect(metadata.results ?? metadata).toEqual(
        expect.arrayContaining([expect.objectContaining({ value: "Ms. 42" })]),
    );

    // edit
    const renamed = `${documentName} renamed`;
    await documentMenu(page, "Edit");
    await page.getByRole("textbox", { name: "Name" }).fill(renamed);
    await page.getByRole("combobox", { name: "Read Direction" }).selectOption("ltr");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByRole("heading", { level: 1, name: renamed })).toBeVisible();
    await page.reload();
    await expect(page.getByRole("heading", { level: 1, name: renamed })).toBeVisible();
    expect(await (await page.request.get(api)).json()).toMatchObject({ read_direction: "ltr" });

    // delete, once the dashboard has loaded: a request still in flight after
    // the delete gets a 403 and shows as a page error
    await page.waitForLoadState("networkidle");
    await documentMenu(page, "Delete Document");
    await page.getByRole("button", { name: "Delete", exact: true }).click();
    await expect(page).not.toHaveURL(new RegExp(`/document/${documentId}/`));
    expect((await page.request.get(api)).status()).toBe(404);
});
