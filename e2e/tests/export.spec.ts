/**
 * Scenario 8, export: export a transcribed page in every format, from the
 * images page (JSON, which the interface does not offer, through the API),
 * read each file, then find the newest on the downloads page.
 */
import { test, expect, api, authFile, transcribedPage, TEXTS } from "./fixtures";
import type { Page } from "@playwright/test";
import { inflateRawSync } from "node:zlib";

test.use({ storageState: authFile("owner") });

type Download = { fingerprint: string; label: string; file_url: string };

/** The downloads of a document's exports ("Export <document name>"),
 * newest first. */
async function exportsOf(page: Page, documentId: number): Promise<Download[]> {
    const { name } = await api(page).get(`/api/documents/${documentId}/`);
    return (await api(page).all("/api/downloads/")).filter((d: Download) => d.label === `Export ${name}`);
}

/** The files of a zip, by name: enough of the format for the exports,
 * which Python's zipfile writes with the sizes in each local header. */
function unzip(zip: Buffer): Record<string, string> {
    const files: Record<string, string> = {};
    let at = 0;
    while (zip.readUInt32LE(at) === 0x04034b50) {
        const method = zip.readUInt16LE(at + 8);
        const size = zip.readUInt32LE(at + 18);
        const nameLength = zip.readUInt16LE(at + 26);
        const extraLength = zip.readUInt16LE(at + 28);
        const name = zip.toString("utf8", at + 30, at + 30 + nameLength);
        const start = at + 30 + nameLength + extraLength;
        const data = zip.subarray(start, start + size);
        files[name] = (method === 8 ? inflateRawSync(data) : data).toString("utf8");
        at = start + size;
    }
    return files;
}

/** Wait for the export task to make one more file; return its name and its
 * text (a zip's files put end to end). */
async function nextExport(page: Page, documentId: number, before: number) {
    await expect
        .poll(async () => (await exportsOf(page, documentId)).length, { timeout: 60_000, intervals: [1000] })
        .toBe(before + 1);
    const [download] = await exportsOf(page, documentId);
    const response = await page.request.get(download.file_url);
    expect(response.status()).toBe(200);
    const filename = /filename="?([^";]+)/.exec(response.headers()["content-disposition"] ?? "")?.[1] ?? "";
    const bytes = await response.body();
    const body = filename.endsWith(".zip") ? Object.values(unzip(bytes)).join("\n") : bytes.toString("utf8");
    return { filename, body };
}

const FORMATS = [
    // label in the File Format list, extension, a bit of the format
    { name: "Text", extension: "txt", marker: "" },
    { name: "PageXML", extension: "zip", marker: "PcGts" },
    { name: "ALTO", extension: "zip", marker: "<alto" },
    { name: "OpenITI Markdown", extension: "zip", marker: "######OpenITI#" },
    { name: "OpenITI TEI XML", extension: "zip", marker: "<TEI" },
];

test("export a page in every format, find it on the downloads page", async ({ page }) => {
    test.setTimeout(4 * 60_000);
    const { documentId, layer } = await transcribedPage(page);

    for (const [count, format] of FORMATS.entries()) {
        await test.step(format.name, async () => {
            await page.goto(`/document/${documentId}/images/`);
            await page.getByRole("listitem").getByRole("checkbox").check({ force: true });
            await page.getByRole("button", { name: "Export", exact: true }).first().click();
            await page.getByRole("combobox", { name: "Transcription" }).selectOption({ label: "Reading" });
            await page.getByRole("combobox", { name: "File Format" }).selectOption({ label: format.name });
            await page.getByRole("button", { name: "Export", exact: true }).last().click();

            const { filename, body } = await nextExport(page, documentId, count);
            expect(filename).toMatch(new RegExp(`^export_doc${documentId}_.*\\.${format.extension}$`));
            expect(body).toContain(format.marker);
            for (const text of TEXTS) expect(body).toContain(text);
        });
    }

    await test.step("JSON, through the API", async () => {
        await api(page).post(`/api/documents/${documentId}/export/`, {
            transcription: layer,
            file_format: "json",
            // required: the lines of pageWithLines are in no region
            region_types: ["Undefined", "Orphan"],
        });
        const { filename, body } = await nextExport(page, documentId, FORMATS.length);
        expect(filename).toMatch(/_json_.*\.zip$/);
        for (const text of TEXTS) expect(body).toContain(text);
    });

    await test.step("the downloads page lists the newest one", async () => {
        // (ten to a page, newest first, other tests' exports among them)
        const [newest] = await exportsOf(page, documentId);
        await page.goto("/downloads/");
        const row = page.getByRole("row").filter({ hasText: newest.fingerprint.slice(0, 12) });
        await expect(row).toContainText(newest.label);
    });
});
