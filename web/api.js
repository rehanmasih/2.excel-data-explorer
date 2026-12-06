/* Thin wrapper around the Python JSON API. */
const Api = (() => {
  async function get(path, params = {}) {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") qs.set(k, v);
    });
    const url = `/api/${path}${qs.toString() ? "?" + qs : ""}`;
    let res;
    try {
      res = await fetch(url, { headers: { Accept: "application/json" } });
    } catch {
      throw new Error("Cannot reach the server. Check your connection and try again.");
    }
    let body = null;
    try { body = await res.json(); } catch { /* not JSON */ }
    if (!res.ok) throw new Error((body && body.error) || `Request failed (${res.status}).`);
    return body;
  }
  return {
    stats: () => get("stats"),
    records: (p) => get("records", p),
    record: (id) => get("record", { id }),
    categories: () => get("categories"),
    subcategories: (category) => get("subcategories", { category }),
    products: () => get("products"),
    founders: () => get("founders"),
  };
})();
