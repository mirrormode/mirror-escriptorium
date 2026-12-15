/**
 * Scenario 6, transcription: type lines in the transcription modal, look at
 * a line's history and restore an earlier version, compare two layers,
 * correct and split a line's baseline in the modal;
 * upload a recognition model and transcribe a page with it (a real kraken
 * task).
 */
import { test, expect, api, authFile, fixture, transcribedPage, TEXTS, unique } from "./fixtures";
import type { Page } from "@playwright/test";

test.use({ storageState: authFile("owner") });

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

test("move a baseline point in the zoomed modal, then split the line", async ({ page }) => {
    const { documentId, partId, layer, lines } = await transcribedPage(page);
    const baselines = async (): Promise<{ pk: number; baseline: number[][] }[]> =>
        (await api(page).all(`/api/documents/${documentId}/parts/${partId}/lines/`)).sort(
            (a: { order: number }, b: { order: number }) => a.order - b.order,
        );
    await openEditor(page, documentId, partId, "Reading");
    await page.getByText(TEXTS[0]).click();
    const modal = page.locator("#trans-modal");
    await modal.locator(".escr-baseline-toggle").click();
    const points = modal.locator(".baseline-editor-overlay .baseline-point");
    await expect(points).toHaveCount(2);

    /** Where the two points are on the screen, and how many screen pixels an image pixel has. */
    const onScreen = async (length: number) => {
        const [left, right] = await Promise.all(
            [0, 1].map(async (index) => {
                const box = (await points.nth(index).boundingBox())!;
                return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
            }),
        );
        return { left, right, scale: (right.x - left.x) / length };
    };
    const drag = async (from: { x: number; y: number }, to: { x: number; y: number }) => {
        await page.mouse.move(from.x, from.y);
        await page.mouse.down();
        await page.mouse.move(to.x, to.y, { steps: 5 });
        await page.mouse.up();
    };

    // text which is not saved yet must survive all of the following
    const input = modal.locator("#trans-input");
    await input.fill("Incipit liber unsaved");

    // zoom in on the left point, then drag it: it must follow the mouse in
    // the coordinates of the image
    const initial = await onScreen(500);
    await page.mouse.move(initial.left.x, initial.left.y);
    for (let i = 0; i < 5; i++) await page.mouse.wheel(0, -100);
    await expect.poll(async () => (await onScreen(500)).scale).toBeGreaterThan(initial.scale * 1.5);
    const zoomed = await onScreen(500);
    const mask = modal.locator(".baseline-editor-overlay polygon");
    const oldMask = (await mask.getAttribute("points"))!;
    await drag(zoomed.left, { x: zoomed.left.x + 60, y: zoomed.left.y - 12 });
    const moved = [100 + 60 / zoomed.scale, 180 - 12 / zoomed.scale];
    await expect.poll(async () => (await baselines())[0].baseline[0][0]).not.toBe(100);
    const [start, end] = (await baselines())[0].baseline;
    expect(Math.abs(start[0] - moved[0])).toBeLessThanOrEqual(2);
    expect(Math.abs(start[1] - moved[1])).toBeLessThanOrEqual(2);
    expect(end).toEqual([600, 180]);

    // the worker calculates a new mask, which frames the line again
    await expect(mask).not.toHaveAttribute("points", oldMask, { timeout: 30_000 });
    await expect(input).toHaveValue("Incipit liber unsaved");
    await input.fill(TEXTS[0]);

    // cut out a piece in the middle: the line keeps the left part and its
    // text, the right part becomes the next line, without text
    await modal.getByRole("button", { name: "Reset zoom and position" }).click();
    const reset = await onScreen(600 - start[0]);
    await modal.locator(".escr-cut-toggle").click();
    const middle = { x: (reset.left.x + reset.right.x) / 2, y: (reset.left.y + reset.right.y) / 2 };
    await drag({ x: middle.x - 20, y: middle.y - 15 }, { x: middle.x + 20, y: middle.y + 15 });
    await expect.poll(async () => (await baselines())[0].baseline[1][0]).toBeLessThan(600);
    // the order of the lines follows in a request of its own
    await expect
        .poll(async () => (await baselines()).map((line) => line.baseline[1][1]).slice(1))
        .toEqual([180, 300, 420]);

    const [left, right, ...others] = await baselines();
    expect(left.pk).toBe(lines[0]);
    expect(left.baseline[0]).toEqual(start);
    expect(right.baseline[1]).toEqual([600, 180]);
    const gap = right.baseline[0][0] - left.baseline[1][0];
    expect(Math.abs(gap - 40 / reset.scale)).toBeLessThanOrEqual(3);
    expect(others.map((line) => line.pk)).toEqual(lines.slice(1));
    const [leftText, rightText] = await contents(page, documentId, partId, layer, [left.pk, right.pk]);
    expect(leftText).toBe(TEXTS[0]);
    expect(rightText ?? "").toBe("");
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
