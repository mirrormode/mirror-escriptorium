import axios from "axios";
import "../../../src/api";
import { sameOriginApiUrl } from "../../../src/api/sameOrigin";

describe("sameOriginApiUrl", () => {
    it("makes an absolute API URL relative to the /api baseURL", () => {
        expect(
            sameOriginApiUrl("http://localhost:8080/api/projects/?page=2&paginate_by=10"),
        ).toBe("/projects/?page=2&paginate_by=10");
    });

    it("works whatever the host, scheme and port the server put in it", () => {
        expect(sameOriginApiUrl("https://internal:8443/api/documents/4/parts/")).toBe(
            "/documents/4/parts/",
        );
    });

    it("leaves relative URLs alone", () => {
        expect(sameOriginApiUrl("/projects/")).toBe("/projects/");
        expect(sameOriginApiUrl(undefined)).toBe(undefined);
    });

    it("leaves absolute URLs outside the API alone", () => {
        const iiif = "https://iiif.example.org/iiif/2/manifest.json";
        expect(sameOriginApiUrl(iiif)).toBe(iiif);
    });
});

describe("axios request interceptor", () => {
    it("is installed by src/api, so a store following `next` stays on this origin", async () => {
        const handlers = axios.interceptors.request.handlers.filter(Boolean);
        const config = await handlers.reduce(
            async (c, h) => h.fulfilled(await c),
            Promise.resolve({ url: "http://localhost:8080/api/projects/?page=2" }),
        );
        expect(config.url).toBe("/projects/?page=2");
    });
});
