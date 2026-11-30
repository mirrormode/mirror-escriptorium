jest.mock("../../../src/api", () => ({
    retrieveCollaborators: jest.fn(),
    retrieveCurrentUser: jest.fn(),
    retrieveGroups: jest.fn(),
    retrieveModels: jest.fn(),
}));

import { retrieveCurrentUser } from "../../../src/api";
import user from "../../../vue/store/modules/user";

describe("user store", () => {
    it("is not a superuser by default", () => {
        expect(user.state().isSuperuser).toBe(false);
    });

    it("fetchCurrentUser stores is_staff and is_superuser", async () => {
        retrieveCurrentUser.mockResolvedValue({
            data: {
                can_invite: false,
                can_train: true,
                is_staff: true,
                is_superuser: true,
                first_name: "",
                username: "admin",
            },
        });
        const state = user.state();
        const commit = (type, payload) => user.mutations[type](state, payload);
        await user.actions.fetchCurrentUser({ commit, dispatch: jest.fn() });
        expect(state.isStaff).toBe(true);
        expect(state.isSuperuser).toBe(true);
    });
});
