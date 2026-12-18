<template>
    <VMenu
        placement="right-end"
        theme="vertical-menu"
        :triggers="['click']"
    >
        <button
            :aria-label="label"
            class="escr-globalnav-icon escr-language-switcher-btn"
            type="button"
        >
            <LanguageIcon />
            <span>{{ currentLanguage.toUpperCase() }}</span>
        </button>
        <template #popper>
            <!-- a real form: the browser follows the redirect and shows errors -->
            <form
                method="post"
                :action="setLanguageUrl"
                @submit="setNext"
            >
                <input
                    type="hidden"
                    name="csrfmiddlewaretoken"
                    :value="csrfToken"
                >
                <input
                    type="hidden"
                    name="next"
                >
                <ul class="escr-vertical-menu">
                    <li
                        v-for="lang in languages"
                        :key="lang.code"
                    >
                        <button
                            type="submit"
                            name="language"
                            :value="lang.code"
                            :lang="lang.code"
                            :class="{ preselected: lang.code === currentLanguage }"
                        >
                            <span>{{ lang.name }}</span>
                        </button>
                    </li>
                </ul>
            </form>
        </template>
    </VMenu>
</template>

<script>
import { Menu as VMenu } from "floating-vue";
import LanguageIcon from "../Icons/LanguageIcon/LanguageIcon.vue";

export default {
    name: "EscrLanguageSwitcher",
    components: {
        VMenu,
        LanguageIcon,
    },
    props: {
        setLanguageUrl: {
            type: String,
            required: true,
        },
        /** Objects with the `code` and the local `name` of a language. */
        languages: {
            type: Array,
            required: true,
        },
        currentLanguage: {
            type: String,
            required: true,
        },
        label: {
            type: String,
            default: "Switch language",
        },
        csrfToken: {
            type: String,
            default: "",
        },
    },
    methods: {
        setNext(event) {
            event.target.elements.next.value = window.location.pathname + window.location.search;
        },
    },
};
</script>
