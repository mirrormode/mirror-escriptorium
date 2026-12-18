jest.mock("@recogito/recogito-js", () => ({ Recogito: jest.fn() }));
jest.mock("floating-vue", () => ({ Dropdown: {} }));

import DiploPanel from "../../../vue/components/DiploPanel.vue";

const { methods } = DiploPanel;

describe("DiploPanel line order", () => {
    let ctx, diplomaticLines;
    const shown = () =>
        Array.from(diplomaticLines.children).map((el) => el.dataset.linePk + el.textContent);

    beforeEach(() => {
        diplomaticLines = document.createElement("div");
        [1, 2, 3, 4].forEach((pk) => {
            diplomaticLines.innerHTML += `<div data-line-pk="${pk}">text ${pk}</div>`;
        });
        ctx = {
            $refs: { diplomaticLines },
            allLines: [1, 2, 3, 4].map((pk) => ({ pk })),
            appendLine: jest.fn(),
            isRegionsModeEnabled: false,
            isSortModeEnabled: true,
        };
    });

    it("keeps the text of a dragged line", () => {
        // the line was dropped, but its new order is not in the store yet
        diplomaticLines.appendChild(diplomaticLines.firstChild);
        methods.constrainLineNumber.call(ctx);
        expect(shown()).toEqual(["2text 2", "3text 3", "4text 4", "1text 1"]);
    });

    it("assigns the lines by their position while the text is edited", () => {
        ctx.isSortModeEnabled = false;
        diplomaticLines.firstChild.remove();
        diplomaticLines.appendChild(document.createElement("div")).textContent = "new";
        methods.constrainLineNumber.call(ctx);
        expect(shown()).toEqual(["1text 2", "2text 3", "3text 4", "4new"]);
    });

    it("shows any new order", () => {
        ctx.allLines = [3, 4, 2, 1].map((pk) => ({ pk }));
        diplomaticLines.appendChild(document.createElement("div")).textContent = "extra";
        methods.sortLineElements.call(ctx);
        expect(shown()).toEqual(["3text 3", "4text 4", "2text 2", "1text 1", "undefinedextra"]);
    });

    it("does not send a failed move again", async () => {
        jest.spyOn(console, "log").mockImplementation(() => {});
        const dispatch = jest.fn(async (name) => {
            if (name === "lines/move") throw new Error("offline");
        });
        Object.assign(ctx, { $store: { dispatch }, movedLines: [{ pk: 1, order: 2 }] });
        await methods.moveLines.call(ctx);
        expect(ctx.movedLines).toEqual([]);
        expect(dispatch.mock.calls[1][0]).toBe("alerts/add");
        console.log.mockRestore();
    });
});
