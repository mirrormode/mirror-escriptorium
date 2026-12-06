import alerts from "../../../vue/store/modules/alerts";

/** The messages addError shows for an axios error. */
async function messagesFor(error) {
    const commit = jest.fn();
    jest.spyOn(console, "error").mockImplementation(() => {});
    await alerts.actions.addError({ commit }, error);
    return commit.mock.calls.map(([, alert]) => alert.message);
}

const answer = (status, data) => ({
    message: `Request failed with status code ${status}`,
    response: { status, data, config: { baseURL: "/api", url: "/documents/1/import/" } },
});

describe("alerts store", () => {
    describe("addError", () => {
        it("shows eScriptorium's own error", async () => {
            expect(await messagesFor(answer(400, { status: "error", error: "Already processing." })))
                .toEqual(["Error: Already processing."]);
        });

        it("shows DRF's validation errors, by field", async () => {
            const data = { upload_file: ["Couldn't parse the given file"], non_field_errors: ["Bad mode"] };
            expect(await messagesFor(answer(400, data))).toEqual([
                "Error for field upload_file: Couldn't parse the given file",
                "Error: Bad mode",
            ]);
        });

        it("falls back to the request's error", async () => {
            expect(await messagesFor(answer(500, "<html>")))
                .toEqual(["Request failed with status code 500: /api/documents/1/import/"]);
        });
    });
});
