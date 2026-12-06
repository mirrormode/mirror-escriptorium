/**
 * Nightly: search with Elasticsearch. The app needs DISABLE_ELASTICSEARCH=False
 * and ELASTICSEARCH_URL, which the `index` command run here uses too.
 */
import { spawnSync } from "node:child_process";
import path from "node:path";
import { test, expect, api, authFile, pageWithLines, unique } from "../fixtures";
import type { Page } from "@playwright/test";

test.use({ storageState: authFile("owner") });

/** What an instance's cron job does: index a document's lines in Elasticsearch. */
function index(documentId: number): string {
    const run = spawnSync("python", ["manage.py", "index", "-v", "2", "--document-pks", String(documentId)], {
        cwd: path.join(__dirname, "..", "..", "..", "app"),
        env: { ...process.env, DJANGO_SETTINGS_MODULE: "escriptorium.e2e_settings" },
        encoding: "utf-8",
    });
    // the command logs its errors and still exits 0
    return `${run.stdout}${run.stderr}`;
}

/** A new document with three transcribed lines, the second holding `word`. */
async function documentWith(page: Page, word: string) {
    const { documentId, partId } = await pageWithLines(page);
    const layer = await api(page).post(`/api/documents/${documentId}/transcriptions/`, { name: "Reading" });
    const lines = (await api(page).all(`/api/documents/${documentId}/parts/${partId}/lines/`)).sort(
        (a: { order: number }, b: { order: number }) => a.order - b.order,
    );
    const texts = ["prima linea", `secunda ${word} linea`, "tertia linea"];
    for (const [i, line] of lines.entries()) {
        await api(page).post(`/api/documents/${documentId}/parts/${partId}/transcriptions/`, {
            line: line.pk,
            transcription: layer.pk,
            content: texts[i],
        });
    }
    const { name } = await api(page).get(`/api/documents/${documentId}/`);
    return { documentId, partId, name };
}

async function search(page: Page, query: string) {
    await page.goto("/search/");
    await page.getByRole("textbox", { name: "Query" }).fill(query);
    await page.getByRole("button", { name: "Search", exact: true }).click();
}

test("search finds an indexed line, for its owner only", async ({ page, pageAs }) => {
    // one made-up word, found nowhere else
    const word = unique("verbum").replace("-", "");
    const { documentId, partId, name } = await documentWith(page, word);
    expect(index(documentId)).toContain("Inserted 3 new entries");

    // quoted: an exact match. Each line is indexed with its neighbours as
    // context, so the line comes first, then the lines before and after it
    // (Elasticsearch shows what it indexed within a second)
    await expect(async () => {
        await search(page, `"${word}"`);
        await expect(page.getByRole("heading", { name: "Results (3)" })).toBeVisible({ timeout: 1000 });
    }).toPass({ timeout: 20_000 });
    const hit = page.getByRole("row").nth(1);
    await expect(hit).toContainText(`secunda ${word} linea`);
    await expect(hit.locator("strong", { hasText: word })).toBeVisible();
    await expect(hit).toContainText("Line #2");
    await expect(hit.locator("a.btn-primary")).toHaveAttribute(
        "href",
        `/document/${documentId}/part/${partId}/edit/`,
    );

    // unquoted, with a typo: the fuzzy match still finds it
    await search(page, `${word.slice(0, -1)}q`);
    const documentLink = page.getByRole("link", { name, exact: true }).first();
    await expect(documentLink).toBeVisible();
    // the document's link narrows the results to it
    await documentLink.click();
    await expect(page).toHaveURL(new RegExp(`document=${documentId}`));
    await expect(page.getByRole("heading", { name: "Results (3)" })).toBeVisible();

    // someone the document isn't shared with finds nothing
    const stranger = await pageAs("stranger");
    await search(stranger, `"${word}"`);
    await expect(stranger.getByRole("heading", { name: "Results (0)" })).toBeVisible();
    await expect(stranger.getByText("No results matched your search.")).toBeVisible();
});
