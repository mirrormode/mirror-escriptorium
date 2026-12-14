import { mount } from "@vue/test-utils";
import LanguageSwitcher from "../../../vue/components/LanguageSwitcher/LanguageSwitcher.vue";

// render the menu's content inline instead of in a floating popper
const VMenu = { template: "<div><slot /><slot name=\"popper\" /></div>" };

const languages = [
    { code: "en", name: "English" },
    { code: "fr", name: "français" },
    { code: "de", name: "Deutsch" },
];

function mountSwitcher(propsData = {}) {
    return mount(LanguageSwitcher, {
        propsData: {
            setLanguageUrl: "/prefix/i18n/setlang/",
            languages,
            currentLanguage: "fr",
            csrfToken: "token",
            ...propsData,
        },
        stubs: { VMenu },
    });
}

describe("LanguageSwitcher", () => {
    it("shows the current language on its button", () => {
        const button = mountSwitcher().find(".escr-language-switcher-btn");
        expect(button.text()).toBe("FR");
        expect(button.attributes("aria-label")).toBe("Switch language");
    });

    it("uses the label it is given", () => {
        const wrapper = mountSwitcher({ label: "Changer de langue" });
        expect(wrapper.find(".escr-language-switcher-btn").attributes("aria-label"))
            .toBe("Changer de langue");
    });

    it("posts to the given URL with the CSRF token", () => {
        const form = mountSwitcher().find("form");
        expect(form.attributes("method")).toBe("post");
        expect(form.attributes("action")).toBe("/prefix/i18n/setlang/");
        expect(form.find("input[name=\"csrfmiddlewaretoken\"]").element.value).toBe("token");
    });

    it("offers one submit button per language", () => {
        const buttons = mountSwitcher().findAll("button[name=\"language\"]");
        expect(buttons.wrappers.map((button) => button.attributes("value")))
            .toEqual(["en", "fr", "de"]);
        expect(buttons.wrappers.map((button) => button.text()))
            .toEqual(["English", "français", "Deutsch"]);
        expect(buttons.wrappers.every((button) => button.attributes("type") === "submit"))
            .toBe(true);
    });

    it("marks only the current language", () => {
        const buttons = mountSwitcher().findAll("button[name=\"language\"]");
        expect(buttons.wrappers.map((button) => button.classes("preselected")))
            .toEqual([false, true, false]);
    });

    it("sends the current page as the page to return to", async () => {
        window.history.pushState({}, "", "/prefix/documents/?page=2");
        const wrapper = mountSwitcher();
        const next = wrapper.find("input[name=\"next\"]");
        expect(next.element.value).toBe("");
        await wrapper.find("form").trigger("submit");
        expect(next.element.value).toBe("/prefix/documents/?page=2");
    });
});
