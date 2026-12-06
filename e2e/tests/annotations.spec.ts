/**
 * Scenario 7, ontology and annotations: change a document's types in the
 * ontology modal; annotate a page's image (Annotorious) and its text
 * (Recogito) in the page editor.
 */
import { test, expect, api, authFile, pageWithLines } from "./fixtures";
import type { Page } from "@playwright/test";

test.use({ storageState: authFile("owner") });

async function openEditor(page: Page, documentId: number, partId: number) {
    await page.goto(`/document/${documentId}/part/${partId}/edit/`);
    await page.waitForLoadState("networkidle");
}

async function addPanel(page: Page, name: string) {
    await page.getByRole("button", { name: "Add Panel" }).click();
    await page.locator(".escr-vertical-menu").getByRole("button", { name }).click();
}

test("change the document's types in the ontology modal", async ({ page }) => {
    const { documentId, partId } = await pageWithLines(page);
    await openEditor(page, documentId, partId);
    await page.getByRole("button", { name: "Manage Ontology" }).click();

    // regions: stop using a default type
    await page.getByRole("row", { name: /^DamageZone/ }).getByRole("checkbox").uncheck();
    // lines: add one of our own
    await page.getByText("Line Types", { exact: true }).click();
    await page.getByRole("button", { name: "Add New" }).click();
    await page.locator("table").last().getByRole("textbox").first().fill("Rubric");
    await page.getByRole("button", { name: "Save", exact: true }).click();

    await expect
        .poll(async () => {
            const document = await api(page).get(`/api/documents/${documentId}/`);
            return {
                regions: document.valid_block_types.map((t: { name: string }) => t.name).includes("DamageZone"),
                lines: document.valid_line_types.map((t: { name: string }) => t.name).includes("Rubric"),
            };
        })
        .toEqual({ regions: false, lines: true });
});

test("annotate the page's image", async ({ page }) => {
    const { documentId, partId } = await pageWithLines(page);
    const taxonomy = await api(page).post(`/api/documents/${documentId}/taxonomies/annotations/`, {
        name: "Initial",
        marker_type: "Rectangle",
        marker_detail: "#ff0000",
        typology: { name: "Decoration" },
    });
    await openEditor(page, documentId, partId);
    await addPanel(page, "Image Annotation");

    // pick the taxonomy, then draw a rectangle on the image
    await page.locator(`#anno-taxo-${taxonomy.pk}`).click();
    const img = page.locator("#source-panel-img");
    const box = (await img.boundingBox())!;
    await page.mouse.move(box.x + box.width * 0.1, box.y + box.height * 0.2);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width * 0.3, box.y + box.height * 0.5, { steps: 10 });
    await page.mouse.up();
    await page.getByRole("button", { name: "Ok", exact: true }).click();

    const annotationsUrl = `/api/documents/${documentId}/parts/${partId}/annotations/image/`;
    await expect.poll(async () => (await api(page).all(annotationsUrl)).length).toBe(1);
    const [annotation] = await api(page).all(annotationsUrl);
    expect(annotation.taxonomy).toBe(taxonomy.pk);
    // the rectangle is in the page's pixels: about 100,120 to 300,300
    const xs = annotation.coordinates.map((point: number[]) => point[0]);
    expect(Math.min(...xs)).toBeGreaterThan(50);
    expect(Math.max(...xs)).toBeLessThan(400);

    // it is still there after a reload
    await openEditor(page, documentId, partId);
    await expect(page.locator("#source-zoom-container .a9s-annotation")).toHaveCount(1);
});

test("annotate the page's text", async ({ page }) => {
    const { documentId, partId } = await pageWithLines(page);
    const [manual] = await api(page).all(`/api/documents/${documentId}/transcriptions/`);
    const lines = (await api(page).all(`/api/documents/${documentId}/parts/${partId}/lines/`)).sort(
        (a: { order: number }, b: { order: number }) => a.order - b.order,
    );
    for (const [index, text] of ["Incipit liber primus", "de natura rerum", "capitulum primum"].entries()) {
        await api(page).post(`/api/documents/${documentId}/parts/${partId}/transcriptions/`, {
            line: lines[index].pk,
            transcription: manual.pk,
            content: text,
        });
    }
    const taxonomy = await api(page).post(`/api/documents/${documentId}/taxonomies/annotations/`, {
        name: "Place",
        marker_type: "Background Color",
        marker_detail: "#00ff00",
        typology: { name: "Named entities" },
    });
    await openEditor(page, documentId, partId);
    await addPanel(page, "Text / Line Ordering");

    // pick the taxonomy, then select a word of the second line
    await page.locator(`#anno-taxo-${taxonomy.pk}`).click();
    await page.locator("#diplomatic-lines").getByText("de natura rerum").dblclick({ position: { x: 60, y: 8 } });
    await page.getByRole("button", { name: "Ok", exact: true }).click();

    const annotationsUrl = `/api/documents/${documentId}/parts/${partId}/annotations/text/`;
    await expect.poll(async () => (await api(page).all(annotationsUrl)).length).toBe(1);
    const [annotation] = await api(page).all(annotationsUrl);
    expect(annotation.taxonomy).toBe(taxonomy.pk);
    expect(annotation.start_line).toBe(lines[1].pk);
    expect(annotation.end_line).toBe(lines[1].pk);
    expect(annotation.end_offset).toBeGreaterThan(annotation.start_offset);
});
