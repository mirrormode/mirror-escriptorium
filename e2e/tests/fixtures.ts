import { readFileSync } from "node:fs";
import path from "node:path";
import { test as base, expect, type Page } from "@playwright/test";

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

/** Collect JS errors, console errors and server errors of a page. */
export function watchPage(page: Page): PageProblems {
    const problems: PageProblems = { errors: [] };
    page.on("pageerror", (error) => {
        // the first frames say which script failed
        const where = (error.stack ?? "").split("\n").slice(1, 3).map((l) => l.trim()).join(" ");
        problems.errors.push(`JS error: ${error.message} ${where}`);
    });
    page.on("console", (message) => {
        // failed requests are reported through their response, below
        if (message.type() === "error" && !message.text().startsWith("Failed to load resource")) {
            problems.errors.push(`console error: ${message.text()}`);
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
 * Every test fails if its page showed a JS error, a console error or a
 * server error, even when its own assertions passed.
 */
export const test = base.extend<{ pageProblems: PageProblems }>({
    pageProblems: [
        async ({ page }, use) => {
            const problems = watchPage(page);
            await use(problems);
            expect(problems.errors, "errors shown by the page").toEqual([]);
        },
        { auto: true },
    ],
});

export { expect };
