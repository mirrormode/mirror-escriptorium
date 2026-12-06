/**
 * Scenario 10, models and training: upload a model, share it, delete it;
 * start a training and cancel it (a real training belongs in a nightly
 * job); the training quota shows.
 */
import { test, expect, api, authFile, fixture, pageWithLines, seed, unique } from "./fixtures";
import type { Page } from "@playwright/test";

test.use({ storageState: authFile("owner") });

type Model = { pk: number; name: string; training: boolean; file: string | null };

/** A page of `count` transcribed lines in a "Reading" layer: the training
 * keeps a tenth of the lines to evaluate the model, so it needs ten. */
async function pageToTrainOn(page: Page, count = 12) {
    const ys = Array.from({ length: count }, (_, i) => 60 + i * 45);
    const { documentId, partId } = await pageWithLines(page, ys);
    const layer = await api(page).post(`/api/documents/${documentId}/transcriptions/`, { name: "Reading" });
    for (const [index, line] of (await api(page).all(`/api/documents/${documentId}/parts/${partId}/lines/`)).entries()) {
        await api(page).post(`/api/documents/${documentId}/parts/${partId}/transcriptions/`, {
            line: line.pk,
            transcription: layer.pk,
            content: `linea ${index + 1} de natura rerum`,
        });
    }
    return documentId;
}

test("start a training from the training page and cancel it", async ({ page }) => {
    test.setTimeout(3 * 60_000);
    const documentId = await pageToTrainOn(page);
    const { name } = await api(page).get(`/api/documents/${documentId}/`);
    const modelName = `trained-${name}`;

    // stage the document's page, trained on its "Reading" layer
    await page.goto("/training/");
    await page.getByText("E2E project", { exact: true }).click();
    await page.getByRole("textbox", { name: "Search documents..." }).fill(name);
    await expect(page.getByRole("tabpanel").getByRole("row")).toHaveCount(2); // the filter is done
    await page.getByRole("row", { name: new RegExp(name) }).getByRole("cell").first().click();
    await page.getByRole("tab", { name: "Selected Documents and Parts" }).click();
    await page.getByRole("button", { name: new RegExp(`^${name} \\(1\\)`) }).click();
    await page.getByRole("tabpanel").getByRole("combobox").selectOption({ label: "Reading" });
    await page.getByRole("button", { name: "Save Collection" }).click();
    await expect(page.getByText("Collection saved successfully!")).toBeVisible();

    await page.getByRole("textbox", { name: "Model Name" }).fill(modelName);
    await page.getByRole("button", { name: "Start Training" }).click();
    await expect(page.getByText("Training job successfully queued!")).toBeVisible();
    const model = async (): Promise<Model | undefined> =>
        (await api(page).all("/api/models/")).find((m: Model) => m.name === modelName);
    // the models page lists a model once it has a file, which a training
    // writes at the end of its first epoch
    await expect
        .poll(async () => {
            const m = await model();
            return Boolean(m?.training && m.file);
        }, { timeout: 90_000, intervals: [1000] })
        .toBe(true);

    try {
        // cancel it from the models page
        await page.goto("/models/");
        // (an icon button: its title gives it no accessible name here)
        await page.getByRole("row", { name: new RegExp(modelName) }).locator("button.cancel-training").click();
        await expect.poll(async () => (await model())?.training).toBe(false);
    } finally {
        // a training left running would hold a worker for the other tests
        const left = await model();
        if (left?.training) await api(page).post(`/api/models/${left.pk}/cancel_training/`);
    }
    // the quotas page counts the canceled task's time
    await page.goto("/quotas/");
    await expect(page.getByText("GPU usage", { exact: true })).toBeVisible();
    await expect(
        page.getByRole("row").filter({ hasText: "core.tasks.train_from_collection" }).filter({ hasText: "Canceled" }).first(),
    ).toBeVisible();
});

test("upload a model, share it with a user, delete it", async ({ page, pageAs }) => {
    const modelName = unique("model");
    await page.goto("/models/new/");
    await page.getByRole("textbox", { name: "Name" }).fill(modelName);
    await page.locator('input[type="file"]').setInputFiles(fixture("tiny.mlmodel"));
    await page.getByRole("button", { name: "Upload" }).click();
    const row = page.getByRole("row", { name: new RegExp(`^${modelName} `) });
    await expect(row).toBeVisible();
    const model = (await api(page).all("/api/models/")).find((m: Model) => m.name === modelName);

    // share it: the stranger now sees it among their models
    const stranger = await pageAs("stranger");
    const strangerSees = async () =>
        (await api(stranger).all("/api/models/")).some((m: Model) => m.name === modelName);
    expect(await strangerSees()).toBe(false);
    await page.goto(`/model/${model.pk}/rights/`);
    await page.getByRole("textbox", { name: "User" }).fill(seed.users.stranger);
    await page.getByTitle("Add right").click();
    await expect(page.getByRole("row", { name: new RegExp(seed.users.stranger) })).toBeVisible();
    expect(await strangerSees()).toBe(true);

    // delete it from the models page
    page.on("dialog", (dialog) => dialog.accept());
    await page.goto("/models/");
    await row.locator("button.btn-danger").click();
    await expect(row).toHaveCount(0);
    expect((await api(page).all("/api/models/")).some((m: Model) => m.name === modelName)).toBe(false);
});
