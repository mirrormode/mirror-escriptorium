import DiploLine from "../../../vue/components/DiploLine.vue";

const orderWatcher = DiploLine.options.watch["line.order"];

describe("DiploLine", () => {
    describe("line.order watcher", () => {
        it("repositions element and updates content when parentNode exists", () => {
            const ctx = {
                $parent: { sortLineElements: jest.fn() },
                getEl: jest.fn(() => ({ parentNode: {} })),
                line: { order: 1, currentTrans: { content: "hello" } },
                setElContent: jest.fn(),
            };
            orderWatcher.call(ctx, 1, 0);
            expect(ctx.$parent.sortLineElements).toHaveBeenCalled();
            expect(ctx.setElContent).toHaveBeenCalledWith("hello");
        });
    });

    it("moves a new line to its place unless it is the last one", async () => {
        const $parent = {
            $refs: { diplomaticLines: { childElementCount: 2 } },
            allLines: [{ pk: 5 }, { pk: 2 }],
            appendLine: jest.fn(),
            sortLineElements: jest.fn(),
        };
        const mount = async (pk) => {
            [].concat(DiploLine.options.mounted).pop().call({ $parent, line: { pk } });
            await Vue.nextTick();
        };
        await mount(2);
        expect($parent.sortLineElements).not.toHaveBeenCalled();
        await mount(5);
        expect($parent.sortLineElements).toHaveBeenCalled();
    });
});
