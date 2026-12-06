/**
 * Scenario 5, segmentation: run the default model on a page (real kraken
 * on the CPU), then edit the result in the page editor and undo, redo and
 * reload. The editor's canvas is driven with its keyboard shortcuts.
 */
import { test, expect, addPage, api, authFile, newDocument } from "./fixtures";
import type { Page } from "@playwright/test";

test.use({ storageState: authFile("owner") });

type Line = { pk: number; order: number; baseline: number[][]; typology: number | null };

const linesOf = async (page: Page, documentId: number, partId: number) =>
    (await api(page).all(`/api/documents/${documentId}/parts/${partId}/lines/`)).length;

test("segment a page with the default model", async ({ page }) => {
    test.setTimeout(4 * 60_000);
    const documentId = await newDocument(page);
    const part = await addPage(page, documentId, "folio1.png");

    await page.goto(`/document/${documentId}/images/`);
    await page.getByRole("listitem").filter({ hasText: "folio1.png" }).getByRole("checkbox").check({ force: true });
    await page.getByRole("button", { name: "Segment", exact: true }).first().click();
    await expect(page.getByRole("heading", { name: /segment/i })).toBeVisible();
    await page.getByRole("checkbox", { name: "Lines", exact: true }).check();
    await page.getByRole("button", { name: "Segment", exact: true }).last().click();

    // the fixture page has three dark lines
    await expect
        .poll(() => linesOf(page, documentId, part.pk), { timeout: 3 * 60_000, intervals: [2000] })
        .toBeGreaterThanOrEqual(3);
});

/** A page with the fixture's three lines, created through the API in the
 * order of `ys` (their baselines' height). */
async function pageWithLines(page: Page, ys = [180, 300, 420]) {
    const documentId = await newDocument(page);
    const part = await addPage(page, documentId, "folio1.png");
    for (const y of ys) {
        await api(page).post(`/api/documents/${documentId}/parts/${part.pk}/lines/`, {
            document_part: part.pk,
            baseline: [[100, y], [600, y]],
            mask: [[100, y - 45], [600, y - 45], [600, y + 5], [100, y + 5]],
        });
    }
    return { documentId, partId: part.pk };
}

/** Where a point of the page image (in its pixels) is on the screen. */
async function onScreen(page: Page, x: number, y: number) {
    const img = page.locator("#seg-zoom-container img.panel-img");
    const box = (await img.boundingBox())!;
    const naturalWidth = await img.evaluate((el: HTMLImageElement) => el.naturalWidth);
    const scale = box.width / naturalWidth;
    return { x: box.x + x * scale, y: box.y + y * scale };
}

test("edit the lines in the editor, undo and redo, reload", async ({ page }) => {
    // created bottom to top: the reading order is upside down
    const { documentId, partId } = await pageWithLines(page, [420, 300, 180]);
    const lines = () => linesOf(page, documentId, partId);
    await page.goto(`/document/${documentId}/part/${partId}/edit/`);
    await expect(page.locator("#seg-zoom-container img.panel-img")).toBeVisible();
    await page.waitForLoadState("networkidle");

    // select every line and delete them
    await page.keyboard.press("Control+a");
    await page.keyboard.press("Delete");
    await expect.poll(lines).toBe(0);

    // undo brings them back, redo deletes them again, undo once more
    await page.getByRole("button", { name: "undo" }).click();
    await expect.poll(lines).toBe(3);
    await page.keyboard.press("Control+y");
    await expect.poll(lines).toBe(0);
    await page.keyboard.press("Control+z");
    await expect.poll(lines).toBe(3);

    // draw a fourth line below the text: a click starts it, a click ends it
    await page.keyboard.press("a");
    const start = await onScreen(page, 150, 530);
    const end = await onScreen(page, 700, 530);
    await page.mouse.click(start.x, start.y);
    await page.mouse.move(end.x, end.y, { steps: 10 });
    await page.mouse.click(end.x, end.y);
    await expect.poll(lines).toBe(4);
    const drawn = (await api(page).all(`/api/documents/${documentId}/parts/${partId}/lines/`)).find(
        (line: { baseline: number[][] }) => line.baseline[0][1] > 480,
    );
    expect(drawn.baseline[0][0]).toBeGreaterThan(120);
    expect(drawn.baseline.at(-1)[0]).toBeGreaterThan(650);
    // adding a line recalculated the reading order: top to bottom
    const order = async () =>
        (await api(page).all(`/api/documents/${documentId}/parts/${partId}/lines/`))
            .sort((a: Line, b: Line) => a.order - b.order)
            .map((line: Line) => (line.baseline[0][1] > 480 ? "drawn" : line.baseline[0][1]));
    await expect.poll(order).toEqual([180, 300, 420, "drawn"]);

    // what the server has is what the editor shows after a reload
    await page.reload();
    await page.waitForLoadState("networkidle");
    await expect(page.locator("#seg-data-binding > *")).toHaveCount(4);
});


test("set a line's type and move a baseline point", async ({ page }) => {
    const { documentId, partId } = await pageWithLines(page);
    const linesUrl = `/api/documents/${documentId}/parts/${partId}/lines/`;
    const lineAt = async (y: number): Promise<Line> =>
        (await api(page).all(linesUrl)).find((line: Line) => line.baseline[0][1] === y);
    await page.goto(`/document/${documentId}/part/${partId}/edit/`);
    await expect(page.locator("#seg-zoom-container img.panel-img")).toBeVisible();
    await page.waitForLoadState("networkidle");

    // select the top line by clicking its baseline, then give it a type
    const onBaseline = await onScreen(page, 350, 180);
    await page.mouse.click(onBaseline.x, onBaseline.y);
    const { valid_line_types: types } = await api(page).get(`/api/documents/${documentId}/`);
    const { pk: typePk, name: typeName } = types[0];
    await page.getByRole("button", { name: "Change type" }).click();
    // reading the menu's text fails on this page ("this.setItem is not a
    // function" inside Playwright); its buttons can still be found by name
    await page.locator("#type-select-menu").getByRole("button", { name: new RegExp(`^${typeName}`) }).click();
    await expect.poll(async () => (await lineAt(180)).typology).toBe(typePk);

    // drag the end of its baseline further right
    const from = await onScreen(page, 600, 180);
    const to = await onScreen(page, 800, 180);
    await page.mouse.move(from.x, from.y);
    await page.mouse.down();
    await page.mouse.move(to.x, to.y, { steps: 10 });
    await page.mouse.up();
    await expect.poll(async () => (await lineAt(180)).baseline.at(-1)![0]).toBeGreaterThan(750);
});

