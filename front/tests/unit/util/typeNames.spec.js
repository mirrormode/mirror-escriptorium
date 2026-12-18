import { getChangedTypeNames, renameTypes } from "../../../src/editor/util/typeNames";

describe("types of lines and regions after a change of the ontology", () => {
    const oldTypes = [
        { pk: 1, name: "kept" },
        { pk: 2, name: "old name" },
        { pk: 3, name: "removed" },
    ];
    const newTypes = [
        { pk: 11, name: "kept" },
        { pk: 2, name: "new name" },
        { pk: 4, name: "added" },
    ];

    it("follow renamed and removed types", () => {
        const elements = ["kept", "old name", "removed", undefined].map((type) => ({ type }));
        renameTypes(elements, getChangedTypeNames(oldTypes, newTypes));
        expect(elements.map((e) => e.type)).toEqual(["kept", "new name", undefined, undefined]);
    });

    it("are not changed without types", () => {
        expect(getChangedTypeNames(undefined, newTypes).size).toBe(0);
    });
});
