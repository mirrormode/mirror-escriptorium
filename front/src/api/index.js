import axios from "axios";
import { sameOriginApiUrl } from "./sameOrigin";

axios.defaults.baseURL = "/api";
axios.defaults.xsrfCookieName = "csrftoken";
axios.defaults.xsrfHeaderName = "X-CSRFToken";
axios.defaults.withCredentials = true;

// follow the API's absolute "next" URLs on the current origin (see sameOrigin.js)
axios.interceptors.request.use((config) => ({
    ...config,
    url: sameOriginApiUrl(config.url),
}));

export * from "./collection";
export * from "./document";
export * from "./documentPart";
export * from "./fonts";
export * from "./project";
export * from "./scripts";
export * from "./user";
