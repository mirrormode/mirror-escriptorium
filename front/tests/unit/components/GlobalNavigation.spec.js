import { createLocalVue, mount } from "@vue/test-utils";
import Vuex from "vuex";
import GlobalNavigation from "../../../vue/components/GlobalNavigation/GlobalNavigation.vue";

const localVue = createLocalVue();
localVue.use(Vuex);

// render the menus' content inline instead of in a floating popper
const VMenu = { template: "<div><slot /><slot name=\"popper\" /></div>" };

function mountNav({ isStaff = false, isSuperuser = false } = {}) {
    const store = new Vuex.Store({
        modules: {
            user: {
                namespaced: true,
                state: { canInvite: false, canTrain: false, isStaff, isSuperuser },
                actions: { fetchCurrentUser: jest.fn() },
            },
        },
    });
    return mount(GlobalNavigation, {
        localVue,
        store,
        propsData: { isAuthenticated: true, searchDisabled: true },
        stubs: { VMenu },
    });
}

describe("GlobalNavigation", () => {
    beforeAll(() => {
        window.matchMedia = jest.fn().mockReturnValue({ matches: false });
    });

    const statusLink = (wrapper) => wrapper.find("a[href=\"/instance/status/\"]");

    it("hides the instance status link from users", () => {
        expect(statusLink(mountNav()).exists()).toBe(false);
    });

    it("hides the instance status link from staff who aren't superusers", () => {
        const wrapper = mountNav({ isStaff: true });
        expect(wrapper.find("a[href=\"/admin/\"]").exists()).toBe(true);
        expect(statusLink(wrapper).exists()).toBe(false);
    });

    it("shows the instance status link to superusers", () => {
        const wrapper = mountNav({ isStaff: true, isSuperuser: true });
        expect(statusLink(wrapper).exists()).toBe(true);
        expect(statusLink(wrapper).text()).toBe("Instance Status");
    });
});
