/* Thin wrapper around the Python JSON API (cookie session, same origin). */
const Api = (() => {
  const handlers = { authLost: () => {}, passwordChange: () => {} };

  async function request(method, path, { params = {}, body } = {}) {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") qs.set(k, v);
    });
    const url = `/api/${path}${qs.toString() ? "?" + qs : ""}`;
    const options = { method, credentials: "same-origin", headers: { Accept: "application/json" } };
    if (body !== undefined) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    let res;
    try {
      res = await fetch(url, options);
    } catch {
      throw new Error("Cannot reach the server. Check your connection and try again.");
    }
    let data = null;
    try { data = await res.json(); } catch { /* not JSON */ }
    if (!res.ok) {
      const err = new Error((data && data.error) || `Request failed (${res.status}).`);
      err.status = res.status;
      err.code = data && data.code;
      if (res.status === 401 && path !== "auth/login") handlers.authLost();
      if (res.status === 403 && err.code === "password_change_required") handlers.passwordChange();
      throw err;
    }
    return data;
  }
  const get = (path, params) => request("GET", path, { params });

  return {
    setHandlers(h) { Object.assign(handlers, h); },
    // session
    login: (username, password) => request("POST", "auth/login", { body: { username, password } }),
    logout: () => request("POST", "auth/logout", { body: {} }),
    me: () => get("auth/me"),
    changePassword: (current_password, new_password) =>
      request("POST", "auth/password", { body: { current_password, new_password } }),
    // data
    stats: () => get("stats"),
    records: (p) => get("records", p),
    record: (id) => get("record", { id }),
    categories: () => get("categories"),
    subcategories: (category) => get("subcategories", { category }),
    // editing & comments
    updateRecord: (id, fields) => request("PATCH", "record", { params: { id }, body: { fields } }),
    comments: (record_id) => get("comments", { record_id }),
    addComment: (record_id, field, text) =>
      request("POST", "comments", { body: { record_id, field: field || null, text } }),
    deleteComment: (record_id, id) => request("DELETE", "comments", { params: { record_id, id } }),
    // users (admin)
    users: () => get("users"),
    createUser: (body) => request("POST", "users", { body }),
    updateUser: (username, body) => request("PATCH", "users", { params: { username }, body }),
  };
})();
