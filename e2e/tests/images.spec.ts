/**
 * Scenario 4, the images page: reorder and delete pages; rotate one (from
 * the page editor's toolbar, where the new interface has it).
 */
import { test, expect, addPage, api, authFile, newDocument } from "./fixtures";
import type { Page } from "@playwright/test";

test.use({ storageState: authFile("owner") });

/** The page names in document order, through the API. */
async function pageOrder(page: Page, documentId: number) {
    const parts = await api(page).all(`/api/documents/${documentId}/parts/`);
    return parts
        .sort((a: { order: number }, b: { order: number }) => a.order - b.order)
        .map((part: { original_filename: string }) => part.original_filename);
}

/** Tick the card of a page on the images page (force: the checkbox is
 * visually hidden, its label draws a round one over it). */
async function select(page: Page, filename: string) {
    await page.getByRole("checkbox", { name: new RegExp(`^Select .* - ${filename.replace(".", "\\.")}$`) }).check({ force: true });
}

test("reorder and delete pages", async ({ page }) => {
    const documentId = await newDocument(page);
    for (const name of ["a.png", "b.png", "c.png"]) {
        await addPage(page, documentId, "folio1.png", name);
    }
    await page.goto(`/document/${documentId}/images/`);
    await expect(page.getByText(/^Element \d+ - /)).toHaveCount(3);

    // move the last page to the top
    await page.getByText("Reorder", { exact: true }).click();
    await select(page, "c.png");
    await page.getByRole("button", { name: "Move to top" }).click();
    await expect.poll(() => pageOrder(page, documentId)).toEqual(["c.png", "a.png", "b.png"]);
    await page.reload();
    await expect(page.getByText(/^Element 1 - /)).toHaveText(/c\.png/);

    // delete the middle one
    await select(page, "a.png");
    await page.locator(".escr-image-selection-toolbar .context-menu-button").click();
    await page.getByRole("button", { name: "Delete" }).click();
    await page.getByRole("button", { name: "Delete", exact: true }).last().click();
    await expect(page.getByText(/^Element \d+ - /)).toHaveCount(2);
    await expect.poll(() => pageOrder(page, documentId)).toEqual(["c.png", "b.png"]);
});

test("rotate a page from the editor", async ({ page }) => {
    const documentId = await newDocument(page);
    const part = await addPage(page, documentId, "folio1.png");
    const url = `/api/documents/${documentId}/parts/${part.pk}/`;
    const [width, height] = (await api(page).get(url)).image.size;

    await page.goto(`/document/${documentId}/part/${part.pk}/edit/`);
    await page.getByRole("button", { name: "Rotate Clockwise" }).click();
    await expect.poll(async () => (await api(page).get(url)).image.size).toEqual([height, width]);
});
