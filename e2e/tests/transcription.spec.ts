/**
 * Scenario 6, transcription: type lines in the transcription modal, look at
 * a line's history and restore an earlier version, compare two layers;
 * upload a recognition model and transcribe a page with it (a real kraken
 * task).
 */
import { test, expect, api, authFile, fixture, pageWithLines, unique } from "./fixtures";
import type { Page } from "@playwright/test";

test.use({ storageState: authFile("owner") });

const TEXTS = ["Incipit liber primus", "de natura rerum", "capitulum primum"];

/** A page of three lines, transcribed in a new layer named `name`. */
async function transcribedPage(page: Page, name = "Reading") {
    const { documentId, partId } = await pageWithLines(page);
    const layer = await api(page).post(`/api/documents/${documentId}/transcriptions/`, { name });
    const lines = (await api(page).all(`/api/documents/${documentId}/parts/${partId}/lines/`)).sort(
        (a: { order: number }, b: { order: number }) => a.order - b.order,
    );
    for (const [index, line] of lines.entries()) {
        await api(page).post(`/api/documents/${documentId}/parts/${partId}/transcriptions/`, {
            line: line.pk,
            transcription: layer.pk,
            content: TEXTS[index],
        });
    }
    return { documentId, partId, layer: layer.pk as number, lines: lines.map((l: { pk: number }) => l.pk) };
}

/** What the layer says on each line, in line order. */
async function contents(page: Page, documentId: number, partId: number, layer: number, lines: number[]) {
    const all = await api(page).all(`/api/documents/${documentId}/parts/${partId}/transcriptions/`);
    return lines.map(
        (line) => all.find((t: { line: number; transcription: number }) => t.line === line && t.transcription === layer)?.content,
    );
}

async function openEditor(page: Page, documentId: number, partId: number, layer: string) {
    await page.goto(`/document/${documentId}/part/${partId}/edit/`);
    await page.waitForLoadState("networkidle");
    await page.getByRole("combobox", { name: "Change the visible transcription layer" }).selectOption({ label: layer });
}

test("type lines in the transcription modal, restore a version", async ({ page }) => {
    const { documentId, partId, layer, lines } = await transcribedPage(page);
    const current = () => contents(page, documentId, partId, layer, lines);
    await openEditor(page, documentId, partId, "Reading");

    // open the first line from the transcription panel, correct it, go to
    // the next one with Enter and correct that one too
    await page.getByText(TEXTS[0]).click();
    const input = page.locator("#trans-modal #trans-input");
    await expect(input).toHaveValue(TEXTS[0]);
    await input.fill("Incipit liber primum");
    await input.press("Enter");
    await expect(input).toHaveValue(TEXTS[1]);
    await input.fill("de natura rerum, I");
    await input.press("Enter");
    await expect.poll(current).toEqual(["Incipit liber primum", "de natura rerum, I", TEXTS[2]]);

    // back to the first line: its history holds the text it replaced
    await input.press("ArrowUp");
    await input.press("ArrowUp");
    await expect(input).toHaveValue("Incipit liber primum");
    await page.locator("#trans-modal").getByText("Transcription history").click();
    const version = page.locator("#trans-modal #history .escr-line-version").filter({ hasText: TEXTS[0] });
    await expect(version).toBeVisible();
    await version.getByRole("button").click();
    await expect(input).toHaveValue(TEXTS[0]);
    await expect.poll(current).toEqual([TEXTS[0], "de natura rerum, I", TEXTS[2]]);

    // what the server has is what the panel shows after a reload
    await page.keyboard.press("Escape");
    await openEditor(page, documentId, partId, "Reading");
    await expect(page.getByText("de natura rerum, I")).toBeVisible();
});

test("compare two layers of a line", async ({ page }) => {
    const { documentId, partId, lines } = await transcribedPage(page);
    const second = await api(page).post(`/api/documents/${documentId}/transcriptions/`, { name: "Second" });
    await api(page).post(`/api/documents/${documentId}/parts/${partId}/transcriptions/`, {
        line: lines[0],
        transcription: second.pk,
        content: "Incipit liber secundus",
    });
    await openEditor(page, documentId, partId, "Reading");

    await page.getByText(TEXTS[0]).click();
    const modal = page.locator("#trans-modal");
    await modal.getByText("Transcription comparison").click();
    await modal.getByRole("button", { name: "Select", exact: true }).click();
    await page.locator(".escr-transcription-selector label").filter({ hasText: "Second" }).click();

    // the other layer's text, with its differences from this one marked
    const row = modal.locator("#comparison .d-table-row").filter({ hasText: "Second" });
    await expect(row).toBeVisible();
    // (the diff goes character by character)
    await expect(row.locator(".cmp-del").first()).toBeVisible();
    await expect(row.locator(".cmp-add").first()).toBeVisible();
});

test("upload a recognition model and transcribe a page with it", async ({ page }) => {
    test.setTimeout(3 * 60_000);
    const { documentId, partId, lines } = await transcribedPage(page);
    const modelName = unique("model");

    // the model is untrained: its text is noise, but kraken loads and runs it
    await page.goto("/models/new/");
    await page.getByRole("textbox", { name: "Name" }).fill(modelName);
    await page.locator('input[type="file"]').setInputFiles(fixture("tiny.mlmodel"));
    await page.getByRole("button", { name: "Upload" }).click();
    await expect(page).not.toHaveURL(/\/models\/new\//);
    const models = await api(page).all("/api/models/");
    expect(models.map((m: { name: string }) => m.name)).toContain(modelName);

    await page.goto(`/document/${documentId}/images/`);
    await page.getByRole("listitem").getByRole("checkbox").check({ force: true });
    await page.getByRole("button", { name: "Transcribe", exact: true }).first().click();
    await page.locator('input[aria-label="Model"]').fill(modelName);
    await page.locator(".escr-autocomplete-options").getByText(modelName).click();
    await page.locator('input[aria-label="Layer Name"]').fill("OCR");
    await page.getByRole("button", { name: "Transcribe", exact: true }).last().click();

    // the task fills a new layer named after the field, one text per line
    await expect
        .poll(
            async () => {
                const layer = (await api(page).all(`/api/documents/${documentId}/transcriptions/`)).find(
                    (t: { name: string }) => t.name === "OCR",
                );
                if (!layer) return 0;
                const texts = await api(page).all(`/api/documents/${documentId}/parts/${partId}/transcriptions/`);
                return texts.filter((t: { transcription: number }) => t.transcription === layer.pk).length;
            },
            { timeout: 2 * 60_000, intervals: [2000] },
        )
        .toBe(lines.length);
});
