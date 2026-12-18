/**
 * Lines and regions refer to their type by name, so they have to follow
 * changes of the ontology.
 *
 * @param {Array} oldTypes the types ({ pk, name }) before the change
 * @param {Array} newTypes the types after the change
 * @returns {Map} new name (undefined if the type was removed) by old name,
 *                only for the names which are no longer valid
 */
export const getChangedTypeNames = (oldTypes = [], newTypes = []) =>
    new Map(
        oldTypes
            .filter((o) => !newTypes.some((n) => n.name === o.name))
            .map((o) => [o.name, newTypes.find((n) => n.pk === o.pk)?.name]),
    );

/**
 * Update the type of the given lines or regions in place.
 */
export const renameTypes = (elements, names) => {
    elements
        .filter((e) => names.has(e.type))
        .forEach((e) => (e.type = names.get(e.type)));
};
