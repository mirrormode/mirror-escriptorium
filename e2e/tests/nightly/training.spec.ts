/**
 * Nightly: real trainings, run to the end on the CPU, then the new model
 * used. The app needs KRAKEN_TRAINING_EPOCHS (two epochs in the nightly
 * job): kraken's defaults train for minutes to hours.
 */
import { test, expect, addPage, api, authFile, pageToTrainOn, pageWithLines, unique } from "../fixtures";
import type { Page } from "@playwright/test";

test.use({ storageState: authFile("owner") });

/** KRAKEN_TRAINING_EPOCHS in the nightly job */
const EPOCHS = Number(process.env.KRAKEN_TRAINING_EPOCHS ?? 2);
const DONE = 3;
const STATES = ["queued", "started", "error", "done", "canceled"];
type Report = { pk: number; workflow_state: number; method: string; messages: string };
type Model = { pk: number; name: string; job: string; training: boolean; file: string | null; versions: unknown[] };

/** Wait for the document's last task of `method` to end, and check it ended well. */
async function taskEnds(page: Page, documentId: number, method: string, timeout: number) {
    const last = async (): Promise<Report | undefined> =>
        (await api(page).all(`/api/tasks/?document=${documentId}`))
            .filter((r: Report) => r.method === method)
            .sort((a: Report, b: Report) => b.pk - a.pk)[0];
    await expect
        .poll(async () => STATES[(await last())?.workflow_state ?? 0], { timeout, intervals: [2000] })
        .toMatch(/^(error|done|canceled)$/);
    const report = (await last())!;
    expect(report.workflow_state, `${method}: ${report.messages}`).toBe(DONE);
}

async function modelNamed(page: Page, name: string): Promise<Model> {
    const model = (await api(page).all("/api/models/")).find((m: Model) => m.name === name);
    expect(model, `model ${name}`).toBeTruthy();
    return model;
}

test("train a recognition model, then transcribe with it", async ({ page }) => {
    test.setTimeout(10 * 60_000);
    const { documentId, partId, layer } = await pageToTrainOn(page);
    const name = unique("nightly-recognition");
    await api(page).post(`/api/documents/${documentId}/train/`, {
        parts: [partId],
        transcription: layer,
        model_name: name,
    });
    await taskEnds(page, documentId, "core.tasks.train", 8 * 60_000);

    const model = await modelNamed(page, name);
    expect(model.job).toBe("Recognize");
    expect(model.training).toBe(false);
    expect(model.file).toBeTruthy();
    // one version an epoch: KRAKEN_TRAINING_EPOCHS took effect
    expect(model.versions).toHaveLength(EPOCHS);
    // the models page lists it, with its accuracy
    await page.goto("/models/");
    await expect(page.getByRole("row", { name: new RegExp(name) })).toBeVisible();

    // the new model transcribes the page it learned, into a new layer
    const ocr = await api(page).post(`/api/documents/${documentId}/transcriptions/`, { name: "Nightly OCR" });
    await api(page).post(`/api/documents/${documentId}/transcribe/`, {
        parts: [partId],
        model: model.pk,
        transcription: ocr.pk,
    });
    await taskEnds(page, documentId, "core.tasks.transcribe", 2 * 60_000);
    const transcribed = (await api(page).all(`/api/documents/${documentId}/parts/${partId}/transcriptions/`))
        .filter((t: { transcription: number }) => t.transcription === ocr.pk);
    expect(transcribed).toHaveLength(12);
});

test("train a segmentation model on two pages, then segment with it", async ({ page }) => {
    test.setTimeout(15 * 60_000);
    // two pages whose three lines of text have their baselines
    const { documentId, partId } = await pageWithLines(page);
    const second = await addPage(page, documentId, "folio2.png");
    for (const y of [180, 300, 420]) {
        await api(page).post(`/api/documents/${documentId}/parts/${second.pk}/lines/`, {
            document_part: second.pk,
            baseline: [[100, y], [600, y]],
            mask: [[100, y - 45], [600, y - 45], [600, y + 5], [100, y + 5]],
        });
    }
    const name = unique("nightly-segmentation");
    await api(page).post(`/api/documents/${documentId}/segtrain/`, {
        parts: [partId, second.pk],
        model_name: name,
    });
    await taskEnds(page, documentId, "core.tasks.segtrain", 12 * 60_000);

    const model = await modelNamed(page, name);
    expect(model.job).toBe("Segment");
    expect(model.training).toBe(false);
    expect(model.file).toBeTruthy();
    // one version an epoch: KRAKEN_TRAINING_EPOCHS took effect
    expect(model.versions).toHaveLength(EPOCHS);

    // the new model segments a new page (two epochs teach it little: the
    // task has to run, not to find the lines)
    const third = await addPage(page, documentId, "folio1.png", "new.png");
    await api(page).post(`/api/documents/${documentId}/segment/`, {
        parts: [third.pk],
        steps: "lines",
        model: model.pk,
    });
    await taskEnds(page, documentId, "core.tasks.segment", 2 * 60_000);
});
