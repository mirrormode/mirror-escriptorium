jest.mock("../../../src/editor/api");

import { actions, getters, initialState, mutations } from "../../../src/editor/store/lines";
import * as api from "../../../src/editor/api";

// lines.js uses lodash as a global `_` (via vendor bundle in production)
global._ = require("lodash");

describe("lines store", () => {
    describe("getters", () => {
        describe("hasMasks", () => {
            it("returns false when no lines have masks", () => {
                const state = {
                    ...initialState(),
                    all: [
                        { pk: 1, baseline: [[0, 0]], mask: null },
                        { pk: 2, baseline: [[1, 0]], mask: null },
                    ],
                };
                expect(getters.hasMasks(state)).toBe(false);
            });

            it("returns true when at least one line has a mask", () => {
                const state = {
                    ...initialState(),
                    all: [
                        { pk: 1, baseline: [[0, 0]], mask: [[0, 0], [1, 0], [1, 1]] },
                        { pk: 2, baseline: [[1, 0]], mask: null },
                    ],
                };
                expect(getters.hasMasks(state)).toBe(true);
            });
        });
    });

    describe("actions", () => {
        describe("move", () => {
            let context, requests, state;
            const order = () => state.all.map((l) => l.pk);
            const flush = () => new Promise((resolve) => setTimeout(resolve));

            beforeEach(() => {
                state = {
                    ...initialState(),
                    all: [1, 2, 3, 4].map((pk, i) => ({ pk, order: i })),
                };
                context = {
                    state,
                    commit: (name, payload) => mutations[name](state, payload),
                    rootState: { document: { id: 1 }, parts: { pk: 10 } },
                };
                requests = [];
                api.moveLines = jest.fn(
                    () => new Promise((resolve, reject) => requests.push({ resolve, reject })),
                );
            });

            it("shows the new order before the response", async () => {
                const move = actions.move(context, [{ pk: 1, order: 2 }]);
                expect(order()).toEqual([2, 3, 1, 4]);
                await flush();
                // the order of the server wins
                const data = [4, 3, 2, 1].map((pk, i) => ({ pk, order: i }));
                requests[0].resolve({ data });
                await move;
                expect(order()).toEqual([4, 3, 2, 1]);
            });

            it("sends a second move after the first one and keeps its order", async () => {
                const first = actions.move(context, [{ pk: 1, order: 3 }]);
                const second = actions.move(context, [{ pk: 4, order: 0 }]);
                await flush();
                expect(api.moveLines).toHaveBeenCalledTimes(1);
                requests[0].resolve({ data: [2, 3, 4, 1].map((pk, i) => ({ pk, order: i })) });
                await first;
                expect(order()).toEqual([4, 2, 3, 1]);
                await flush();
                expect(api.moveLines.mock.calls[1][2]).toEqual({ lines: [{ pk: 4, order: 0 }] });
                requests[1].reject(new Error("offline"));
                await expect(second).rejects.toThrow("offline");
                // only the second move is undone
                expect(order()).toEqual([2, 3, 4, 1]);
            });

            it("does not change the lines of another page", async () => {
                const move = actions.move(context, [{ pk: 1, order: 2 }]);
                await flush();
                mutations.reset(state);
                state.all = [{ pk: 7, order: 0 }, { pk: 8, order: 1 }];
                context.rootState.parts.pk = 11;
                requests[0].resolve({ data: [{ pk: 1, order: 0 }] });
                await move;
                expect(order()).toEqual([7, 8]);
                expect(state.confirmedOrder).toBe(null);
            });
        });

        describe("merge", () => {
            let state, dispatch, commit, rootState, storeGetters;

            beforeEach(() => {
                state = {
                    ...initialState(),
                    all: [
                        { pk: 1, baseline: [[0, 0], [1, 1]], mask: [[0, 0], [1, 0], [1, 1]], region: null, order: 0 },
                        { pk: 2, baseline: [[2, 0], [3, 1]], mask: [[2, 0], [3, 0], [3, 1]], region: null, order: 1 },
                    ],
                    autoOrder: false,
                };
                dispatch = jest.fn().mockResolvedValue();
                commit = jest.fn();
                rootState = { document: { id: 1 }, parts: { pk: 10 } };
                storeGetters = { hasMasks: getters.hasMasks(state) };

                api.mergeLines = jest.fn().mockResolvedValue({
                    data: {
                        lines: {
                            deleted: [{ pk: 1 }, { pk: 2 }],
                            created: { pk: 3, baseline: [[0, 0], [3, 1]], mask: null, transcriptions: [] },
                        },
                    },
                });
            });

            it("dispatches recalculateMasks with the new line pk when lines have masks", async () => {
                await actions.merge(
                    { state, dispatch, commit, rootState, getters: storeGetters },
                    { pks: [1, 2], transcription: 5 },
                );

                expect(dispatch).toHaveBeenCalledWith("recalculateMasks", [3]);
            });

            it("does not dispatch recalculateMasks when no lines have masks", async () => {
                state.all.forEach((l) => (l.mask = null));
                storeGetters = { hasMasks: getters.hasMasks(state) };

                await actions.merge(
                    { state, dispatch, commit, rootState, getters: storeGetters },
                    { pks: [1, 2], transcription: 5 },
                );

                expect(dispatch).not.toHaveBeenCalledWith(
                    "recalculateMasks",
                    expect.anything(),
                );
            });
        });
    });
});
