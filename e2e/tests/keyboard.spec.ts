/**
 * The virtual keyboard (@escriptorium/virtual-keyboard) in the transcription
 * modal: turned on for the document, its keys type into the line.
 */
import { test, expect, api, authFile, transcribedPage, TEXTS } from "./fixtures";

test.use({ storageState: authFile("owner") });

/** The keyboard the test sets up: the package keeps its keyboards in the
 * browser's localStorage, under this key. */
const STORE_KEY = "virtual_keyboard_store";
const KEYBOARD = {
    version: "0.1",
    name: "e2e abbreviations",
    author: "e2e",
    wrapPrefix: "",
    wrapSuffix: "",
    characters: [
        { row: 0, column: 0, character: "ꝑ", keyboard_code: null },
        { row: 0, column: 1, character: "ꝓ", keyboard_code: null },
    ],
};

test("type a line with the virtual keyboard", async ({ page }) => {
    await page.addInitScript(
        ([key, keyboard]) => {
            window.localStorage.setItem(key as string, JSON.stringify({
                keyboards: [keyboard],
                selectedKeyboard: 0,
                selectedKeyboardType: "local",
            }));
        },
        [STORE_KEY, KEYBOARD],
    );
    const { documentId, partId, layer, lines } = await transcribedPage(page);
    await page.goto(`/document/${documentId}/part/${partId}/edit/`);
    await page.waitForLoadState("networkidle");
    await page.getByRole("combobox", { name: "Change the visible transcription layer" }).selectOption({ label: "Reading" });

    // open the first line, turn the keyboard on for this document
    await page.getByText(TEXTS[0]).click();
    const input = page.locator("#trans-modal #trans-input");
    await expect(input).toHaveValue(TEXTS[0]);
    // (force: the checkbox is visually hidden under its icon)
    await page.locator("#trans-modal").getByRole("checkbox", { name: "Virtual keyboard" }).check({ force: true });
    const keyboard = page.locator("#teklia-virtual-keyboard");
    await expect(keyboard).toBeVisible();

    // its keys type at the caret, here the end of the line
    await input.press("End");
    await keyboard.locator("button.key-button", { hasText: "ꝓ" }).click();
    await expect(input).toHaveValue(`${TEXTS[0]}ꝓ`);

    // and the line is saved with it
    await input.press("Enter");
    await expect
        .poll(async () => {
            const all = await api(page).all(`/api/documents/${documentId}/parts/${partId}/transcriptions/`);
            return all.find((t: { line: number; transcription: number }) => t.line === lines[0] && t.transcription === layer)?.content;
        })
        .toBe(`${TEXTS[0]}ꝓ`);
});
