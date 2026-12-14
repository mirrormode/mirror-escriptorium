/**
 * Scenario 3, imports: images, PDF, IIIF, ALTO and PAGE onto existing
 * pages, METS. Each import runs as a Celery task; its pages appear on the
 * images page without a reload, through the websocket.
 */
import { test, expect, api, authFile, fixture, newDocument } from "./fixtures";
import type { Page } from "@playwright/test";

test.use({ storageState: authFile("owner") });

async function openImport(page: Page, documentId: number, tab: string) {
    await page.goto(`/document/${documentId}/images/`);
    await page.getByRole("button", { name: "Import", exact: true }).click();
    await page.getByRole("button", { name: tab, exact: true }).click();
}

/** Wait until the images page shows `count` pages. */
async function expectPages(page: Page, count: number) {
    await expect(page.getByText(/^Element \d+ - /)).toHaveCount(count, { timeout: 60_000 });
}

/** The transcribed lines of a page, through the API. */
async function transcribedLines(page: Page, documentId: number, partId: number) {
    const transcriptions = await api(page).all(
        `/api/documents/${documentId}/parts/${partId}/transcriptions/`,
    );
    return transcriptions.map((line: { content: string }) => line.content);
}

async function uploadImages(page: Page, documentId: number, files: string[]) {
    await openImport(page, documentId, "Images");
    const chooser = page.waitForEvent("filechooser");
    await page.getByRole("button", { name: "Choose files" }).click();
    await (await chooser).setFiles(files.map(fixture));
    await expectPages(page, files.length);
}

test("images, from the dropzone", async ({ page }) => {
    const documentId = await newDocument(page);
    await uploadImages(page, documentId, ["folio1.png", "folio2.png"]);
    // the counter follows the new pages
    await expect(page.locator(".escr-parts-count")).toHaveText("2 images");
    const parts = await api(page).all(`/api/documents/${documentId}/parts/`);
    expect(parts.map((part: { filename: string }) => part.filename).sort()).toEqual(["folio1.png", "folio2.png"]);
});

test("a PDF, one page per PDF page", async ({ page }) => {
    const documentId = await newDocument(page);
    await openImport(page, documentId, "PDF");
    await page.locator('input[type="file"][accept=".pdf"]').setInputFiles(fixture("scan.pdf"));
    await page.getByRole("button", { name: "Upload" }).click();
    await expectPages(page, 2);
});

test("a IIIF manifest, with its images and metadata", async ({ page, baseURL }) => {
    const documentId = await newDocument(page);
    await openImport(page, documentId, "IIIF");
    await page.getByRole("textbox", { name: "IIIF Manifest URI" }).fill(`${baseURL}/e2e/iiif/manifest.json`);
    await page.getByRole("button", { name: "Upload" }).click();
    await expectPages(page, 2);
    const metadata = await api(page).all(`/api/documents/${documentId}/metadata/`);
    expect(metadata).toEqual(expect.arrayContaining([expect.objectContaining({ value: "e2e fixtures" })]));
});

for (const [format, file] of [
    ["ALTO", "folio1.alto.xml"],
    ["PAGE", "folio1.page.xml"],
]) {
    test(`${format} onto an existing page`, async ({ page }) => {
        const documentId = await newDocument(page);
        await uploadImages(page, documentId, ["folio1.png"]);

        await openImport(page, documentId, "XML / ZIP");
        await page.locator('input[type="file"][accept=".zip,.xml"]').setInputFiles(fixture(file));
        await page.getByRole("textbox", { name: "Transcription Name" }).fill(format);
        await page.getByRole("button", { name: "Upload" }).click();

        const [part] = await api(page).all(`/api/documents/${documentId}/parts/`);
        await expect
            .poll(() => transcribedLines(page, documentId, part.pk), { timeout: 60_000 })
            .toEqual(["Incipit liber primus", "de natura rerum", "capitulum primum"]);
    });
}

test("a METS zip: images, lines and their text", async ({ page }) => {
    const documentId = await newDocument(page);
    await openImport(page, documentId, "METS");
    await page.getByText("Upload file", { exact: true }).click();
    await page.locator('input[type="file"][accept=".zip"]').setInputFiles(fixture("book.zip"));
    await page.getByRole("textbox", { name: "Transcription Name" }).fill("METS");
    await page.getByRole("button", { name: "Upload" }).click();
    await expectPages(page, 2);

    const parts = await api(page).all(`/api/documents/${documentId}/parts/`);
    await expect
        .poll(() => transcribedLines(page, documentId, parts[1].pk), { timeout: 60_000 })
        .toEqual(["Explicit liber primus", "incipit secundus", "de caelo et mundo"]);
});

test("a file the server refuses: the modal says why", async ({ page, pageProblems }) => {
    const documentId = await newDocument(page);
    await uploadImages(page, documentId, ["folio1.png"]);

    await openImport(page, documentId, "XML / ZIP");
    await page.locator('input[type="file"][accept=".zip,.xml"]').setInputFiles({
        name: "broken.xml",
        mimeType: "text/xml",
        buffer: Buffer.from("<alto>not closed"),
    });
    await page.getByRole("textbox", { name: "Transcription Name" }).fill("Broken");
    await page.getByRole("button", { name: "Upload" }).click();
    await expect(page.getByText(/Error for field upload_file: Couldn't parse the given file/)).toBeVisible();

    // the 400 and the error the page logs about it are expected
    const expected = (error: string) => /status code 400|HTTP 400/.test(error);
    pageProblems.errors.splice(0, pageProblems.errors.length, ...pageProblems.errors.filter((e) => !expected(e)));
});
