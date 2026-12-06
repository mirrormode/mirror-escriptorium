import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { test as base, expect, type BrowserContext, type Page } from "@playwright/test";

/** What `manage.py e2e_seed` created (written by start-app.sh). */
export interface Seed {
    password: string;
    users: Record<Role, string>;
    project: { pk: number; slug: string };
    document: { pk: number; parts: number[]; transcription: number };
}

export type Role = "owner" | "collaborator" | "legacy" | "stranger" | "staff";

export const seed: Seed = JSON.parse(
    readFileSync(path.join(__dirname, "..", ".seed.json"), "utf-8"),
);

/** Browser state of a logged in user, saved by auth.setup.ts. */
export const authFile = (role: Role) =>
    path.join(__dirname, "..", ".auth", `${role}.json`);

/** Problems a page shows in the browser and would go unnoticed otherwise. */
export interface PageProblems {
    errors: string[];
}

/** Other hosts the app's pages load from, not reported. */
const EXTERNAL_HOSTS_ALLOWED = [
    // the homepage, credits and contributors pages use Google Fonts
    "fonts.googleapis.com",
    "fonts.gstatic.com",
];

/**
 * Collect JS errors, console errors and server errors of a page, and
 * requests to other hosts than the app: the tests must not need the
 * internet. (They are reported, not blocked: with any page.route() in
 * place, the credits page never goes idle.)
 */
export function watchPage(page: Page, problems: PageProblems = { errors: [] }): PageProblems {
    page.on("request", (request) => {
        const host = new URL(request.url()).hostname;
        // data: and blob: URLs have no host
        const local = ["", "localhost", "127.0.0.1"].includes(host);
        if (!local && !EXTERNAL_HOSTS_ALLOWED.includes(host)) {
            problems.errors.push(`request to another host: ${request.url()}`);
        }
    });
    page.on("pageerror", (error) => {
        // the first frames say which script failed
        const where = (error.stack ?? "").split("\n").slice(1, 3).map((l) => l.trim()).join(" ");
        problems.errors.push(`JS error: ${error.message} ${where}`);
    });
    page.on("console", (message) => {
        // failed requests are reported through their response, below
        const failedRequest = message.text().startsWith("Failed to load resource");
        if (message.type() === "error" && !failedRequest) {
            problems.errors.push(`console error: ${message.text()}`);
        }
        // the front is built for production (npm run production)
        if (message.text().includes("running Vue in development mode")) {
            problems.errors.push(`Vue in development mode: ${message.text()}`);
        }
    });
    page.on("response", (response) => {
        const url = new URL(response.url());
        const ownStatic = url.pathname.startsWith("/static/") || url.pathname.startsWith("/media/");
        if (response.status() >= 500 || (ownStatic && response.status() >= 400)) {
            problems.errors.push(`HTTP ${response.status()}: ${response.request().method()} ${url.pathname}`);
        }
    });
    return problems;
}

/**
 * Every test fails if one of its pages showed a JS error, a console error
 * or a server error, even when its own assertions passed.
 *
 * `pageAs(role)` opens another page, logged in as a seeded user (or
 * anonymous), for tests where several people act; it is watched the same way.
 */
export const test = base.extend<{
    pageProblems: PageProblems;
    pageAs: (role?: Role) => Promise<Page>;
}>({
    pageProblems: [
        async ({ page }, use) => {
            const problems = watchPage(page);
            await use(problems);
            expect(problems.errors, "errors shown by the page").toEqual([]);
        },
        { auto: true },
    ],
    pageAs: async ({ browser, baseURL, pageProblems }, use) => {
        const contexts: BrowserContext[] = [];
        await use(async (role?: Role) => {
            const context = await browser.newContext({
                baseURL,
                storageState: role ? authFile(role) : undefined,
            });
            contexts.push(context);
            const page = await context.newPage();
            watchPage(page, pageProblems);
            return page;
        });
        for (const context of contexts) await context.close();
    },
});

export { expect };

/** Where e2e_settings writes the mails (EMAIL_FILE_PATH). */
const mailDir = process.env.E2E_MAIL_DIR ?? path.join(__dirname, "..", "..", "app", "e2e_mail");

/** The mails sent to `to` so far, newest first, quoted-printable decoded. */
function mailsTo(to: string): string[] {
    let files: string[];
    try {
        files = readdirSync(mailDir).map((name) => path.join(mailDir, name));
    } catch {
        return [];
    }
    return files
        .sort((a, b) => statSync(b).mtimeMs - statSync(a).mtimeMs)
        // one file holds every mail of a connection, separated by a line of dashes
        .flatMap((file) => readFileSync(file, "utf-8").split(/^-{79}$/m))
        .filter((mail) => new RegExp(`^To: .*${to.replace(/[.+]/g, "\\$&")}`, "m").test(mail))
        .map((mail) => mail.replace(/=\r?\n/g, "").replace(/=3D/g, "="));
}

/**
 * Wait for a mail to `to` with a link matching `link` (and the text
 * `containing`, to tell it from earlier mails), and return its path
 * and query: the host in a mail can be another one (the password reset uses
 * the Sites framework's domain, example.com in a new database).
 * Mails are sent by the Celery worker, so they can take a moment.
 */
export async function linkInMail(to: string, link: RegExp, containing = ""): Promise<string> {
    let found = "";
    await expect
        .poll(
            () => {
                for (const mail of mailsTo(to).filter((m) => m.includes(containing))) {
                    const match = mail.match(link);
                    if (match) {
                        found = match[0];
                        return true;
                    }
                }
                return false;
            },
            { message: `a mail to ${to} with a link matching ${link}`, timeout: 30_000 },
        )
        .toBe(true);
    const url = new URL(found);
    return url.pathname + url.search;
}

/** A name nobody used yet, for what a test creates. */
export const unique = (prefix: string) => `${prefix}-${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`;

/** The app under test (also playwright.config.ts's baseURL). */
export const baseURL = process.env.E2E_BASE_URL ?? "http://localhost:8000";

/** A file of e2e/fixtures/ (see make_fixtures.py). */
export const fixture = (name: string) => path.join(__dirname, "..", "fixtures", name);

/**
 * The API as the page's user, with the CSRF token Django wants on writes.
 * Answers that are not 2xx throw, with the body, so a test says why.
 */
export function api(page: Page) {
    const call = async (
        method: string,
        url: string,
        data?: unknown,
        multipart?: Record<string, string | { name: string; mimeType: string; buffer: Buffer }>,
    ) => {
        const cookies = await page.context().cookies();
        const csrf = cookies.find((cookie) => cookie.name === "csrftoken")?.value ?? "";
        const response = await page.request.fetch(url, {
            method,
            data,
            multipart,
            headers: { "X-CSRFToken": csrf, Referer: new URL(url, baseURL).href },
        });
        if (!response.ok()) {
            throw new Error(`${method} ${url}: ${response.status()} ${await response.text()}`);
        }
        return response.status() === 204 ? null : response.json();
    };
    return {
        get: (url: string) => call("GET", url),
        post: (url: string, data: unknown) => call("POST", url, data),
        patch: (url: string, data: unknown) => call("PATCH", url, data),
        delete: (url: string) => call("DELETE", url),
        upload: (url: string, multipart: Parameters<typeof call>[3]) =>
            call("POST", url, undefined, multipart),
        /** every result of a paginated list */
        all: async (url: string) => {
            const results = [];
            let next: string | null = url;
            while (next) {
                const body = await call("GET", next);
                results.push(...(body.results ?? body));
                next = body.next ?? null;
            }
            return results;
        },
    };
}

/** A new empty document in the seeded project, for a test that changes one. */
export async function newDocument(page: Page, name = unique("Document")): Promise<number> {
    const document = await api(page).post("/api/documents/", {
        name,
        project: seed.project.slug,
        main_script: "Latin",
        read_direction: "ltr",
        line_offset: 0,
    });
    return document.pk;
}

/** Add a page to a document from a fixture image, under `name` (a page of
 * the same name would be replaced). Returns the page as the API gives it. */
export async function addPage(page: Page, documentId: number, file: string, name = file) {
    return api(page).upload(`/api/documents/${documentId}/parts/`, {
        image: { name, mimeType: "image/png", buffer: readFileSync(fixture(file)) },
    });
}

/** A page with the fixture's three lines, created through the API in the
 * order of `ys` (their baselines' height). */
export async function pageWithLines(page: Page, ys = [180, 300, 420]) {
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

/** The text of the fixture page folio1.png, line by line. */
export const TEXTS = ["Incipit liber primus", "de natura rerum", "capitulum primum"];

/** A page of three lines, transcribed in a new layer named `name`. */
export async function transcribedPage(page: Page, name = "Reading") {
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

/** A page of `count` transcribed lines in a "Reading" layer: the training
 * keeps a tenth of the lines to evaluate the model, so it needs ten. */
export async function pageToTrainOn(page: Page, count = 12) {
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
    return { documentId, partId, layer: layer.pk as number };
}
