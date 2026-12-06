/**
 * Scenario 11, tasks: a document's running task shows on the task
 * monitoring page, which cancels it; the report pages show it.
 */
import { test, expect, addPage, api, authFile, newDocument } from "./fixtures";
import type { Page } from "@playwright/test";

test.use({ storageState: authFile("owner") });

const QUEUED = 0, STARTED = 1, CANCELED = 4;
type Report = { pk: number; document: number; workflow_state: number; method: string };

const reportsOf = async (page: Page, documentId: number): Promise<Report[]> =>
    api(page).all(`/api/tasks/?document=${documentId}`);

test("cancel a document's running task from the task monitoring page", async ({ page }) => {
    test.setTimeout(3 * 60_000);
    // segmenting four pages keeps the worker busy a while (some 20 s a page,
    // two at a time)
    const documentId = await newDocument(page);
    const parts = [];
    for (const name of ["a.png", "b.png", "c.png", "d.png"]) {
        parts.push((await addPage(page, documentId, "folio1.png", name)).pk);
    }
    const { name } = await api(page).get(`/api/documents/${documentId}/`);
    await api(page).post(`/api/documents/${documentId}/segment/`, { parts, steps: "lines" });
    // one task a page, all queued or started
    const states = async () => (await reportsOf(page, documentId)).map((r) => r.workflow_state);
    await expect.poll(states).toHaveLength(parts.length);
    expect((await states()).every((state) => state === QUEUED || state === STARTED)).toBe(true);

    await page.goto("/documents/tasks/");
    await page.getByRole("textbox", { name: "Name..." }).fill(name);
    await page.getByRole("button", { name: "Filter results" }).click();
    const row = page.getByRole("row").filter({ hasText: name });
    await expect(row).toHaveCount(1);
    await row.getByRole("button", { name: "Cancel" }).click();
    const modal = page.locator(`#cancelTasksModal${documentId}`);
    await expect(modal).toContainText(name);
    await modal.getByRole("button", { name: "Cancel tasks" }).click();
    // none left to run; the ones that had not finished are canceled
    await expect
        .poll(async () => (await states()).filter((state) => state === QUEUED || state === STARTED))
        .toEqual([]);
    expect(await states()).toContain(CANCELED);

    // the report pages: the user's task list and the task's own page, the
    // document's reports
    const report = (await reportsOf(page, documentId)).find((r) => r.workflow_state === CANCELED)!;
    await page.goto("/quotas/");
    await expect(
        page.getByRole("row").filter({ hasText: "core.tasks.segment" }).filter({ hasText: "Canceled" }).first(),
    ).toBeVisible();
    await page.goto(`/quotas/${report.pk}/`);
    await expect(page.getByText("Canceled").first()).toBeVisible();
    await page.goto(`/document/${documentId}/reports/`);
    await expect(page.getByRole("main")).toContainText(name);
});
