import { createLocalVue, mount } from "@vue/test-utils";
import Vuex from "vuex";
import GlobalNavigation from "../../../vue/components/GlobalNavigation/GlobalNavigation.vue";

const localVue = createLocalVue();
localVue.use(Vuex);

// render the menus' content inline instead of in a floating popper
const VMenu = { template: "<div><slot /><slot name=\"popper\" /></div>" };

function mountNav({ isStaff = false, isSuperuser = false, propsData = {} } = {}) {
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
        propsData: { isAuthenticated: true, searchDisabled: true, ...propsData },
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

    const languages = [{ code: "en", name: "English" }, { code: "fr", name: "français" }];
    const switcher = (wrapper) => wrapper.find(".escr-language-switcher-btn");

    it("has no language switcher unless it is given languages", () => {
        expect(switcher(mountNav()).exists()).toBe(false);
    });

    it("has no language switcher for a single language", () => {
        const wrapper = mountNav({
            propsData: { setLanguageUrl: "/i18n/setlang/", languages: languages.slice(0, 1) },
        });
        expect(switcher(wrapper).exists()).toBe(false);
    });

    it("shows the language switcher for several languages", () => {
        const wrapper = mountNav({
            propsData: {
                setLanguageUrl: "/i18n/setlang/",
                languages,
                currentLanguage: "fr",
                languageLabel: "Changer de langue",
                csrfToken: "token",
            },
        });
        expect(switcher(wrapper).text()).toBe("FR");
        expect(switcher(wrapper).attributes("aria-label")).toBe("Changer de langue");
        const form = wrapper.find("form[action=\"/i18n/setlang/\"]");
        expect(form.find("input[name=\"csrfmiddlewaretoken\"]").element.value).toBe("token");
    });
});
