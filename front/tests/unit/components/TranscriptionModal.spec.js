import TranscriptionModalComponent from "../../../vue/components/TranscriptionModal.vue";

// TranscriptionModal is declared with Vue.extend, so the default export is a constructor
// and the methods / computed hang off its options
const { methods, computed, watch } = TranscriptionModalComponent.options;

const BOX_KEY = "escr-line-box-height-12";

/**
 * A stand-in for the component instance: the zoom / box height logic only touches its
 * own data, the image container and the store's document id.
 */
const makeContext = (overrides = {}) => {
    const ctx = {
        zoom: { scale: 1, x: 0, y: 0 },
        boxHeight: null,
        legacyModeEnabled: false,
        mainTextDirection: "ltr",
        $store: { state: { document: { id: 12 } } },
        $nextTick: (fn) => fn(),
        $refs: {
            modalImgContainer: {
                clientWidth: 400,
                clientHeight: 100,
                getBoundingClientRect: () => ({ left: 10, top: 20 }),
            },
            transModal: { clientHeight: 800 },
        },
        computeStyles: jest.fn(),
        resetZoom: methods.resetZoom,
        zoomBy: methods.zoomBy,
        boxHeightKey: methods.boxHeightKey,
        loadBoxHeight: methods.loadBoxHeight,
        applyBoxHeight: methods.applyBoxHeight,
        resetBoxHeight: methods.resetBoxHeight,
        ...overrides,
    };
    return ctx;
};

describe("TranscriptionModal line image zoom", () => {
    describe("zoomBy", () => {
        it("zooms around the given point", () => {
            const ctx = makeContext();

            methods.zoomBy.call(ctx, 2, 100, 50);

            // the point under the cursor must stay where it is
            expect(ctx.zoom).toEqual({ scale: 2, x: -100, y: -50 });
        });

        it("zooms around the center of the box by default", () => {
            const ctx = makeContext();

            methods.zoomBy.call(ctx, 2);

            expect(ctx.zoom).toEqual({ scale: 2, x: -200, y: -50 });
        });

        it("never zooms out past 1x", () => {
            const ctx = makeContext();

            methods.zoomBy.call(ctx, 0.5, 0, 0);

            expect(ctx.zoom.scale).toBe(1);
        });

        it("caps the zoom at 10x", () => {
            const ctx = makeContext({ zoom: { scale: 9, x: 0, y: 0 } });

            methods.zoomBy.call(ctx, 5, 0, 0);

            expect(ctx.zoom.scale).toBe(10);
        });
    });

    describe("onExcerptWheel", () => {
        it("zooms in when scrolling up, relative to the box position", () => {
            const ctx = makeContext();
            const wheel = { deltaY: -1, clientX: 110, clientY: 70 };

            methods.onExcerptWheel.call(ctx, wheel);

            expect(ctx.zoom.scale).toBeCloseTo(1.1);
            // cursor at (100, 50) inside the box
            expect(ctx.zoom.x).toBeCloseTo(100 - 100 * 1.1);
            expect(ctx.zoom.y).toBeCloseTo(50 - 50 * 1.1);
        });

        it("zooms out when scrolling down", () => {
            const ctx = makeContext({ zoom: { scale: 2, x: 0, y: 0 } });

            methods.onExcerptWheel.call(ctx, { deltaY: 1, clientX: 10, clientY: 20 });

            expect(ctx.zoom.scale).toBeCloseTo(2 / 1.1);
        });
    });

    describe("panning", () => {
        beforeEach(() => {
            jest.spyOn(window, "addEventListener").mockImplementation(() => {});
            jest.spyOn(window, "removeEventListener").mockImplementation(() => {});
        });

        afterEach(() => {
            jest.restoreAllMocks();
        });

        it("moves the image with the mouse, even when not zoomed", () => {
            const ctx = makeContext();
            const down = { button: 0, clientX: 50, clientY: 50, preventDefault: jest.fn() };

            methods.onExcerptMouseDown.call(ctx, down);
            methods.onExcerptMouseMove.call(ctx, { clientX: 70, clientY: 130 });

            expect(ctx.zoom).toEqual({ scale: 1, x: 20, y: 80 });
        });

        it("keeps panning relative to the current offset", () => {
            const ctx = makeContext({ zoom: { scale: 3, x: -40, y: -10 } });

            methods.onExcerptMouseDown.call(ctx, { button: 0, clientX: 0, clientY: 0, preventDefault: jest.fn() });
            methods.onExcerptMouseMove.call(ctx, { clientX: 5, clientY: 5 });

            expect(ctx.zoom).toEqual({ scale: 3, x: -35, y: -5 });
        });

        it("ignores buttons other than the main one", () => {
            const ctx = makeContext();

            methods.onExcerptMouseDown.call(ctx, { button: 2, clientX: 0, clientY: 0, preventDefault: jest.fn() });

            expect(window.addEventListener).not.toHaveBeenCalled();
        });

        it("stops listening once the mouse is released", () => {
            const ctx = makeContext({ onExcerptMouseMove: jest.fn(), onExcerptMouseUp: jest.fn() });

            methods.onExcerptMouseUp.call(ctx);

            expect(window.removeEventListener).toHaveBeenCalledWith("mousemove", ctx.onExcerptMouseMove);
            expect(window.removeEventListener).toHaveBeenCalledWith("mouseup", ctx.onExcerptMouseUp);
        });
    });

    describe("resetZoom", () => {
        it("goes back to the centered, unzoomed image", () => {
            const ctx = makeContext({ zoom: { scale: 4, x: -30, y: 12 } });

            methods.resetZoom.call(ctx);

            expect(ctx.zoom).toEqual({ scale: 1, x: 0, y: 0 });
        });
    });

    describe("zoomStyle", () => {
        it("translates then scales the image layer", () => {
            const style = computed.zoomStyle.call({ zoom: { scale: 2, x: -10, y: 5 } });

            expect(style.transform).toBe("translate(-10px, 5px) scale(2)");
        });
    });

    describe("zoomTools", () => {
        it("offers the height reset for horizontal text", () => {
            const labels = computed.zoomTools.call({ mainTextDirection: "ltr" }).map((t) => t.label);

            expect(labels).toEqual(["Zoom in", "Zoom out", "Reset zoom and position", "Reset image height"]);
        });

        it("has no height reset for vertical text, whose box sizes itself", () => {
            const labels = computed.zoomTools.call({ mainTextDirection: "ttb" }).map((t) => t.label);

            expect(labels).not.toContain("Reset image height");
        });
    });
});

describe("TranscriptionModal line image box height", () => {
    beforeEach(() => {
        localStorage.clear();
    });

    describe("boxStyle", () => {
        it("is empty until the user picks a height", () => {
            expect(computed.boxStyle.call(makeContext())).toEqual({});
        });

        it("applies the chosen height", () => {
            expect(computed.boxStyle.call(makeContext({ boxHeight: 150 }))).toEqual({ height: "150px" });
        });

        it("is ignored in legacy mode and for vertical text", () => {
            expect(computed.boxStyle.call(makeContext({ boxHeight: 150, legacyModeEnabled: true }))).toEqual({});
            expect(computed.boxStyle.call(makeContext({ boxHeight: 150, mainTextDirection: "ttb" }))).toEqual({});
        });
    });

    describe("persistence", () => {
        it("stores the height per document", () => {
            const ctx = makeContext({ boxHeight: 220, resizeStart: { y: 0, height: 100 } });

            methods.onResizeMouseUp.call(ctx);

            expect(localStorage.getItem(BOX_KEY)).toBe("220");
            expect(ctx.resizeStart).toBeNull();
        });

        it("restores it when the modal opens", () => {
            localStorage.setItem(BOX_KEY, "180");

            expect(methods.loadBoxHeight.call(makeContext())).toBe(180);
        });

        it("does not use another document's height", () => {
            localStorage.setItem("escr-line-box-height-99", "180");

            expect(methods.loadBoxHeight.call(makeContext())).toBeNull();
        });

        it("falls back to the default when storage holds garbage", () => {
            localStorage.setItem(BOX_KEY, "abc");

            expect(methods.loadBoxHeight.call(makeContext())).toBeNull();
        });

        it("does not break when storage is unavailable", () => {
            jest.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
                throw new Error("blocked");
            });

            expect(methods.loadBoxHeight.call(makeContext())).toBeNull();

            jest.restoreAllMocks();
        });

        it("does not store anything if no drag was started", () => {
            const ctx = makeContext({ boxHeight: 220, resizeStart: null });

            methods.onResizeMouseUp.call(ctx);

            expect(localStorage.getItem(BOX_KEY)).toBeNull();
        });
    });

    describe("resizing", () => {
        const start = (ctx) => methods.onResizeMouseDown.call(ctx, {
            button: 0,
            clientY: 100,
            pointerId: 1,
            target: { setPointerCapture: jest.fn() },
        });

        it("follows the pointer and refits the image", () => {
            const ctx = makeContext();

            start(ctx);
            methods.onResizeMouseMove.call(ctx, { clientY: 160 });

            expect(ctx.boxHeight).toBe(160);  // 100px box + 60px dragged
            expect(ctx.computeStyles).toHaveBeenCalled();
        });

        it("captures the pointer so the drag can leave the box", () => {
            const ctx = makeContext();
            const target = { setPointerCapture: jest.fn() };

            methods.onResizeMouseDown.call(ctx, { button: 0, clientY: 0, pointerId: 7, target });

            expect(target.setPointerCapture).toHaveBeenCalledWith(7);
        });

        it("keeps a minimum height", () => {
            const ctx = makeContext();

            start(ctx);
            methods.onResizeMouseMove.call(ctx, { clientY: -500 });

            expect(ctx.boxHeight).toBe(64);
        });

        it("is limited by the modal height", () => {
            const ctx = makeContext();

            start(ctx);
            methods.onResizeMouseMove.call(ctx, { clientY: 5000 });

            expect(ctx.boxHeight).toBe(800);
        });

        it("ignores moves when no drag is running", () => {
            const ctx = makeContext();

            methods.onResizeMouseMove.call(ctx, { clientY: 300 });

            expect(ctx.boxHeight).toBeNull();
        });

        it("resets to the default height and forgets the stored one", () => {
            localStorage.setItem(BOX_KEY, "220");
            const ctx = makeContext({ boxHeight: 220 });

            methods.resetBoxHeight.call(ctx);

            expect(ctx.boxHeight).toBeNull();
            expect(localStorage.getItem(BOX_KEY)).toBeNull();
            expect(ctx.computeStyles).toHaveBeenCalled();
        });
    });
});

/** Lets the promise chains of the save logic finish. */
const flush = () => new Promise((resolve) => setTimeout(resolve, 0));

/**
 * A stand-in for the component with a 1000x1000 image shown at half its size and one
 * line from (100, 200) to (500, 200). `dispatch` answers with `responses[action]`: a
 * value, or a function (which may throw or return a promise).
 */
const makeBaselineContext = ({ responses = {}, autoOrder = true, ...overrides } = {}) => {
    const answers = { "lines/bulkCreate": [{ pk: 9, order: 5 }], ...responses };
    const ctx = makeContext({
        ...methods,
        computeStyles: jest.fn(),
        add: jest.fn(),
        $set: (target, key, value) => {
            target[key] = value;
        },
        $store: {
            state: { document: { id: 12 }, lines: { autoOrder } },
            commit: jest.fn(),
            dispatch: jest.fn(async (action, payload) => {
                const answer = answers[action];
                return typeof answer === "function" ? answer(payload) : answer;
            }),
        },
        image: { size: [1000, 1000] },
        baselineView: { left: 0, top: 0, angle: 0, ratio: 0.5 },
        line: {
            pk: 1, order: 0, region: 3, type: 4, mask: [[100, 150], [500, 150], [500, 210]],
            baseline: [[100, 200], [500, 200]],
        },
        selectedTranscription: 7,
        pendingBaseline: null,
        baselineDraft: null,
        dragPointIndex: null,
        dragOffset: null,
        cutDrag: null,
        isCutMode: false,
        reframePending: false,
        ...overrides,
    });
    Object.defineProperty(ctx, "currentBaseline", { get: computed.currentBaseline });
    return ctx;
};

/** The [action, payload] pairs sent to the store. */
const dispatched = (ctx) => ctx.$store.dispatch.mock.calls;
/** The baselines saved for existing lines, in order. */
const savedBaselines = (ctx) => dispatched(ctx)
    .filter(([action]) => action === "lines/bulkUpdate")
    .map(([, [line]]) => line.baseline);

const serverError = () => {
    throw Object.assign(new Error("failed"), { response: { status: 500 } });
};

describe("TranscriptionModal baseline editor", () => {
    beforeEach(() => {
        jest.spyOn(console, "error").mockImplementation(() => {});
    });

    afterEach(() => {
        jest.restoreAllMocks();
    });

    describe("coordinates", () => {
        it("takes the zoom and pan of the excerpt into account", () => {
            const ctx = makeBaselineContext({ zoom: { scale: 2, x: -30, y: 40 } });

            // box offset (10, 20), zoom 2, image ratio 0.5: one screen pixel is one image pixel
            expect(ctx.eventToImageCoords({ clientX: 110, clientY: 120 }))
                .toEqual({ x: 130, y: 60 });
        });

        it("inverts the transform of a tilted line", () => {
            const ctx = makeBaselineContext({
                baselineView: { left: -20, top: 15, angle: 12, ratio: 0.4 },
            });

            const shown = ctx.imageToExcerpt(320, 210);
            const pos = ctx.containerToImage(shown.x, shown.y);

            expect(pos.x).toBeCloseTo(320);
            expect(pos.y).toBeCloseTo(210);
        });
    });

    describe("dragging a point", () => {
        // the point (500, 200) is shown at (260, 120): box offset (10, 20), ratio 0.5
        const press = (ctx, clientX, clientY) => {
            const event = {
                button: 0, clientX, clientY, preventDefault: jest.fn(), stopPropagation: jest.fn(),
            };
            ctx.onOverlayMouseDown(event);
            return event;
        };

        it("saves the moved point on release", async () => {
            const ctx = makeBaselineContext();

            press(ctx, 260, 120);
            ctx.onBaselineDragMove({ clientX: 280, clientY: 110 });
            ctx.onBaselineDragEnd();
            await flush();

            expect(dispatched(ctx)).toEqual([["lines/bulkUpdate", [{
                pk: 1, region: 3, type: 4, mask: ctx.line.mask,
                baseline: [[100, 200], [540, 180]],
            }]]]);
            expect(ctx.line.baseline).toEqual([[100, 200], [500, 200]]);
        });

        it("leaves a press away from the points to the panning", () => {
            const ctx = makeBaselineContext();

            const event = press(ctx, 160, 120);

            expect(event.stopPropagation).not.toHaveBeenCalled();
            expect(ctx.dragPointIndex).toBeNull();
        });

        it("saves nothing if the point did not move", async () => {
            const ctx = makeBaselineContext();

            press(ctx, 260, 120);
            ctx.onBaselineDragEnd();
            await flush();

            expect(ctx.$store.dispatch).not.toHaveBeenCalled();
        });
    });

    describe("saving", () => {
        it("sends one save after the other", async () => {
            const finish = [];
            const ctx = makeBaselineContext({
                responses: {
                    "lines/bulkUpdate": () => new Promise((resolve) => finish.push(resolve)),
                },
            });
            const first = [[100, 200], [510, 200]];
            const second = [[90, 200], [510, 200]];

            ctx.saveBaseline(ctx.line, first);
            ctx.saveBaseline(ctx.line, second);
            await flush();
            expect(savedBaselines(ctx)).toEqual([first]);

            finish[0]();
            await flush();
            expect(savedBaselines(ctx)).toEqual([first, second]);
            // the end of the first save must not bring the old baseline back
            expect(ctx.currentBaseline).toEqual(second);

            finish[1]();
            await flush();
            expect(ctx.pendingBaseline).toBeNull();
        });

        it("shows the old baseline again and an alert if the save fails", async () => {
            const ctx = makeBaselineContext({ responses: { "lines/bulkUpdate": serverError } });

            ctx.baselineDraft = [[100, 200], [540, 180]];
            ctx.onBaselineDragEnd();
            expect(ctx.currentBaseline).toEqual([[100, 200], [540, 180]]);
            await flush();

            expect(ctx.currentBaseline).toEqual(ctx.line.baseline);
            expect(ctx.add).toHaveBeenCalledTimes(1);
            expect(ctx.add.mock.calls[0][0]).toMatchObject({
                color: "alert",
                message: expect.stringContaining("move the baseline point (error 500)"),
            });
        });

        it("still saves after a failed save", async () => {
            let failed = false;
            const ctx = makeBaselineContext({
                responses: {
                    "lines/bulkUpdate": () => {
                        if (failed) return;
                        failed = true;
                        serverError();
                    },
                },
            });

            const first = ctx.saveBaseline(ctx.line, [[1, 1], [2, 2]]);
            const second = ctx.saveBaseline(ctx.line, [[3, 3], [4, 4]]);

            await expect(first).rejects.toThrow("failed");
            await expect(second).resolves.toBeUndefined();
        });
    });

    describe("cutting", () => {
        // drags over the baseline from x1 to x2
        const cut = async (ctx, x1, x2, y1 = 150, y2 = 250) => {
            ctx.performCut({ x1, y1, x2, y2 });
            await flush();
        };

        it.each([
            ["left", 50, 200, [[200, 200], [500, 200]]],
            ["right", 400, 600, [[100, 200], [400, 200]]],
        ])("trims the %s end", async (_, x1, x2, baseline) => {
            const ctx = makeBaselineContext();

            await cut(ctx, x1, x2);

            expect(savedBaselines(ctx)).toEqual([baseline]);
            expect(dispatched(ctx)).toHaveLength(1);
        });

        it.each([
            ["covers the whole line", 50, 600, 150, 250],
            ["misses the line", 200, 300, 250, 300],
        ])("does nothing if the rectangle %s", async (_, x1, x2, y1, y2) => {
            const ctx = makeBaselineContext();

            await cut(ctx, x1, x2, y1, y2);

            expect(ctx.$store.dispatch).not.toHaveBeenCalled();
        });

        it("does nothing on a plain click", async () => {
            const ctx = makeBaselineContext({ cutDrag: { x1: 300, y1: 198, x2: 302, y2: 202 } });

            ctx.onCutDragEnd();
            await flush();

            expect(ctx.$store.dispatch).not.toHaveBeenCalled();
        });

        it("splits the line, whatever the direction of the drag", async () => {
            const ctx = makeBaselineContext();

            await cut(ctx, 320, 280, 250, 150);

            expect(dispatched(ctx)[0]).toEqual(["lines/bulkCreate", {
                lines: [{ baseline: [[320, 200], [500, 200]], region: 3, type: 4 }],
                transcription: 7,
            }]);
            expect(savedBaselines(ctx)).toEqual([[[100, 200], [280, 200]]]);
            // the segmentation panel draws the new line
            expect(ctx.$store.commit).toHaveBeenCalledWith("lines/load", 9);
            expect(ctx.add).not.toHaveBeenCalled();
        });

        it("removes the points inside the rectangle and keeps the others", async () => {
            const ctx = makeBaselineContext();
            ctx.line.baseline = [[100, 200], [200, 200], [300, 220], [400, 200], [500, 200]];

            await cut(ctx, 250, 350);

            expect(savedBaselines(ctx)).toEqual([[[100, 200], [200, 200], [250, 210]]]);
            expect(dispatched(ctx)[0][1].lines[0].baseline)
                .toEqual([[350, 210], [400, 200], [500, 200]]);
        });

        it("moves the new line after the old one without automatic ordering", async () => {
            const ctx = makeBaselineContext({ autoOrder: false });

            await cut(ctx, 280, 320);

            expect(dispatched(ctx).slice(-1)[0]).toEqual(["lines/move", [{ pk: 9, order: 1 }]]);
        });

        it("leaves the order to the server with automatic ordering", async () => {
            const ctx = makeBaselineContext();

            await cut(ctx, 280, 320);

            expect(dispatched(ctx).map(([action]) => action)).not.toContain("lines/move");
        });

        it("keeps the split if only the move fails", async () => {
            const ctx = makeBaselineContext({
                autoOrder: false,
                responses: { "lines/move": serverError },
            });

            await cut(ctx, 280, 320);

            expect(dispatched(ctx).map(([action]) => action)).not.toContain("lines/bulkDelete");
            expect(ctx.add.mock.calls[0][0].message).toContain("put the new line after this one");
        });

        it("deletes the new line again if the old one can't be shortened", async () => {
            const ctx = makeBaselineContext({ responses: { "lines/bulkUpdate": serverError } });

            await cut(ctx, 280, 320);

            expect(dispatched(ctx).slice(-1)[0]).toEqual(["lines/bulkDelete", [9]]);
            expect(ctx.$store.commit).not.toHaveBeenCalled();
            expect(ctx.currentBaseline).toEqual([[100, 200], [500, 200]]);
            expect(ctx.add.mock.calls[0][0].message).toContain("split the line (error 500)");
        });

        it("leaves the line alone if the new one can't be created", async () => {
            const ctx = makeBaselineContext({ responses: { "lines/bulkCreate": serverError } });

            await cut(ctx, 280, 320);

            expect(dispatched(ctx)).toHaveLength(1);
            expect(ctx.currentBaseline).toEqual([[100, 200], [500, 200]]);
            expect(ctx.add).toHaveBeenCalledTimes(1);
        });
    });

    describe("reframe", () => {
        // the new mask makes the image smaller and moves it
        const newView = { left: 25, top: -10, angle: 0, ratio: 0.4 };
        const withNewView = (overrides) => {
            const ctx = makeBaselineContext(overrides);
            ctx.computeStyles = jest.fn(() => {
                ctx.baselineView = newView;
            });
            return ctx;
        };

        it("frames the line again in the default view", () => {
            const ctx = withNewView();

            ctx.reframe();

            expect(ctx.computeStyles).toHaveBeenCalled();
            expect(ctx.zoom).toEqual({ scale: 1, x: 0, y: 0 });
        });

        it("keeps the scale and the center of a zoomed view", () => {
            const ctx = withNewView({ zoom: { scale: 2, x: -100, y: -60 } });
            const center = ctx.containerToImage(200, 50);

            ctx.reframe();

            expect(ctx.zoom.scale * ctx.baselineView.ratio).toBeCloseTo(1);
            const after = ctx.containerToImage(200, 50);
            expect(after.x).toBeCloseTo(center.x);
            expect(after.y).toBeCloseTo(center.y);
        });
    });

    describe("when the store replaces the line", () => {
        const refreshed = (ctx) => ({ ...ctx.line });

        it("keeps the zoom if it is still the same line", () => {
            const ctx = makeBaselineContext({ zoom: { scale: 2, x: -100, y: -60 } });

            watch.line.call(ctx, refreshed(ctx), ctx.line);

            expect(ctx.zoom).toEqual({ scale: 2, x: -100, y: -60 });
        });

        it("does not abort a running drag", () => {
            const draft = [[100, 200], [540, 180]];
            const ctx = makeBaselineContext({ dragPointIndex: 1, baselineDraft: draft });

            watch.line.call(ctx, refreshed(ctx), ctx.line);

            expect(ctx.baselineDraft).toBe(draft);
            expect(ctx.computeStyles).not.toHaveBeenCalled();
            expect(ctx.reframePending).toBe(true);
        });

        it("resets the zoom and shows the stored text of another line", () => {
            const ctx = makeBaselineContext({
                zoom: { scale: 2, x: 5, y: 5 },
                localTranscription: "stored",
            });
            ctx.$refs.transInput = { value: "typed" };

            watch.line.call(ctx, { ...ctx.line, pk: 2 }, ctx.line);

            expect(ctx.zoom).toEqual({ scale: 1, x: 0, y: 0 });
            expect(ctx.$refs.transInput.value).toBe("stored");
        });
    });
});
