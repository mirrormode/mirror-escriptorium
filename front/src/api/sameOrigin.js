/**
 * The API's paginated responses give the next page as an absolute URL, which
 * the server builds from the Host header it received. Behind a reverse proxy
 * that does not pass that header on, the URL points to an internal address
 * (e.g. http://localhost:8080/api/...), and following it ("Load more") fails
 * with "Network Error".
 *
 * An absolute URL to the API is therefore turned into a path relative to
 * axios' baseURL ("/api"), so the request goes to the origin the page was
 * loaded from. Any other URL is returned unchanged.
 */
export function sameOriginApiUrl(url) {
    if (typeof url !== "string" || !/^https?:\/\//i.test(url)) return url;
    let parsed;
    try {
        parsed = new URL(url);
    } catch (e) {
        return url;
    }
    if (!parsed.pathname.startsWith("/api/")) return url;
    return parsed.pathname.slice("/api".length) + parsed.search;
}
