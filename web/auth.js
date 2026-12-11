/* Sign-in, forced password change, user menu, dialogs and the Users page. */
const $$ = (sel, root = document) => root.querySelector(sel);

/* ---------- Modal dialogs ---------- */
const Modal = {
  open({ title, intro = "", fields = [], submitLabel = "Save", danger = false, onSubmit }) {
    const root = $$("#modalRoot");
    const field = (f) => {
      const id = `mf_${f.name}`;
      const attrs = `id="${id}" name="${f.name}" ${f.required ? "required" : ""} ${f.maxlength ? `maxlength="${f.maxlength}"` : ""}
        ${f.autocomplete ? `autocomplete="${f.autocomplete}"` : 'autocomplete="off"'} autocapitalize="none" spellcheck="false"`;
      const control = f.type === "select"
        ? `<select ${attrs}>${f.options.map((o) => `<option value="${UI.esc(o.value)}" ${o.value === f.value ? "selected" : ""}>${UI.esc(o.label)}</option>`).join("")}</select>`
        : `<input class="input" type="${f.type || "text"}" value="${UI.esc(f.value || "")}" ${attrs}>`;
      return `<div class="field"><label for="${id}">${UI.esc(f.label)}</label>${control}${f.hint ? `<p class="hint">${UI.esc(f.hint)}</p>` : ""}</div>`;
    };
    root.innerHTML = `
      <div class="modal-backdrop" data-backdrop>
        <form class="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle" novalidate>
          <h2 id="modalTitle">${UI.esc(title)}</h2>
          ${intro ? `<p class="muted modal-intro">${UI.esc(intro)}</p>` : ""}
          ${fields.map(field).join("")}
          <div class="form-error" role="alert" hidden></div>
          <div class="modal-actions">
            <button type="button" class="btn" data-cancel>Cancel</button>
            <button type="submit" class="btn ${danger ? "danger" : "primary"}">${UI.esc(submitLabel)}</button>
          </div>
        </form>
      </div>`;
    const form = $$(".modal", root), backdrop = $$("[data-backdrop]", root), err = $$(".form-error", root);
    const submit = $$("[type=submit]", form);
    const close = () => { root.innerHTML = ""; document.removeEventListener("keydown", onKey, true); };
    const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
    document.addEventListener("keydown", onKey, true);
    backdrop.addEventListener("mousedown", (e) => { if (e.target === backdrop) close(); });
    $$("[data-cancel]", form).onclick = close;
    form.onsubmit = async (e) => {
      e.preventDefault();
      err.hidden = true;
      submit.disabled = true;
      try {
        await onSubmit(Object.fromEntries(new FormData(form)));
        close();
      } catch (ex) {
        err.textContent = ex.message;
        err.hidden = false;
        submit.disabled = false;
      }
    };
    const first = $$("input, select", form);
    (first || $$("[type=submit]", form)).focus();
    return { close };
  },

  confirm({ title, message, confirmLabel = "Confirm", danger = false }) {
    return new Promise((resolve) => {
      let done = false;
      const m = Modal.open({ title, intro: message, submitLabel: confirmLabel, danger, onSubmit: async () => { done = true; resolve(true); } });
      const watcher = new MutationObserver(() => {
        if (!$$("#modalRoot .modal")) { watcher.disconnect(); if (!done) resolve(false); }
      });
      watcher.observe($$("#modalRoot"), { childList: true });
      return m;
    });
  },
};

/* ---------- Session / sign-in ---------- */
const Auth = {
  user: null,
  storage: null,
  roles: {},
  onAuthenticated: () => {},

  can(permission) { return !!this.user && this.user.permissions.includes(permission); },

  setSession(payload) {
    this.user = payload.user;
    this.storage = payload.storage;
    this.roles = payload.roles || {};
  },

  _screen(html) {
    document.body.classList.add("logged-out");
    $$("#view").innerHTML = "";
    $$("#userMenu").hidden = true;
    $$("#banner").innerHTML = "";
    Drawer && Drawer.wrap && !Drawer.wrap.hidden && Drawer.close();
    $$("#modalRoot").innerHTML = "";
    const root = $$("#authRoot");
    root.hidden = false;
    root.innerHTML = html;
    return root;
  },

  _leave() {
    document.body.classList.remove("logged-out");
    $$("#authRoot").hidden = true;
    $$("#authRoot").innerHTML = "";
  },

  _brand(title, subtitle) {
    return `<div class="auth-brand"><span class="brand-mark" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M4 5h16M4 12h16M4 19h10"/></svg></span>
      <div><h1>${UI.esc(title)}</h1><p class="muted">${UI.esc(subtitle)}</p></div></div>`;
  },

  showLogin(message = "") {
    this.user = null;
    const root = this._screen(`
      <div class="auth-card card">
        ${this._brand("Excel Data Explorer", "Sign in to continue")}
        ${message ? `<div class="form-info" role="status">${UI.esc(message)}</div>` : ""}
        <form id="loginForm" novalidate>
          <div class="field"><label for="lu">Username</label>
            <input class="input" id="lu" name="username" autocomplete="username" autocapitalize="none" spellcheck="false" required></div>
          <div class="field"><label for="lp">Password</label>
            <div class="pw"><input class="input" id="lp" name="password" type="password" autocomplete="current-password" required>
            <button type="button" class="pw-toggle" aria-label="Show password">Show</button></div></div>
          <div class="form-error" role="alert" hidden></div>
          <button class="btn primary block" type="submit">Sign in</button>
        </form>
      </div>`);
    const form = $$("#loginForm", root), err = $$(".form-error", root), btn = $$("[type=submit]", form);
    this._wirePasswordToggle(root);
    $$("#lu", root).focus();
    form.onsubmit = async (e) => {
      e.preventDefault();
      err.hidden = true;
      const { username, password } = Object.fromEntries(new FormData(form));
      if (!username.trim() || !password) { err.textContent = "Enter your username and password."; err.hidden = false; return; }
      btn.disabled = true; btn.textContent = "Signing in…";
      try {
        this.setSession(await Api.login(username.trim(), password));
        this._afterLogin();
      } catch (ex) {
        err.textContent = ex.message; err.hidden = false;
        btn.disabled = false; btn.textContent = "Sign in";
        $$("#lp", root).select();
      }
    };
  },

  _afterLogin() {
    if (this.user.must_change_password) return this.showForcedPassword();
    this._leave();
    this.renderChrome();
    this.onAuthenticated();
  },

  showForcedPassword() {
    const root = this._screen(`
      <div class="auth-card card">
        ${this._brand("Choose a new password", `Signed in as ${this.user.username}`)}
        <div class="form-info" role="status">For security you must set your own password before continuing.</div>
        <form id="pwForm" novalidate>
          <div class="field"><label for="p0">Current password</label><input class="input" id="p0" name="current" type="password" autocomplete="current-password" required></div>
          <div class="field"><label for="p1">New password</label><input class="input" id="p1" name="next" type="password" autocomplete="new-password" required>
            <p class="hint">At least 8 characters.</p></div>
          <div class="field"><label for="p2">Confirm new password</label><input class="input" id="p2" name="confirm" type="password" autocomplete="new-password" required></div>
          <div class="form-error" role="alert" hidden></div>
          <button class="btn primary block" type="submit">Save password &amp; continue</button>
          <button class="btn block ghost" type="button" id="pwLogout">Sign out</button>
        </form>
      </div>`);
    const form = $$("#pwForm", root), err = $$(".form-error", root);
    $$("#p0", root).focus();
    $$("#pwLogout", root).onclick = () => this.logout();
    form.onsubmit = async (e) => {
      e.preventDefault();
      err.hidden = true;
      const v = Object.fromEntries(new FormData(form));
      try {
        if (v.next !== v.confirm) throw new Error("The new passwords do not match.");
        this.setSession(await Api.changePassword(v.current, v.next));
        UI.toast("Password updated.");
        this._afterLogin();
      } catch (ex) { err.textContent = ex.message; err.hidden = false; }
    };
  },

  _wirePasswordToggle(root) {
    const input = $$("#lp", root), toggle = $$(".pw-toggle", root);
    toggle.onclick = () => {
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      toggle.textContent = show ? "Hide" : "Show";
      toggle.setAttribute("aria-label", show ? "Hide password" : "Show password");
    };
  },

  async logout() {
    try { await Api.logout(); } catch { /* already signed out */ }
    this.user = null;
    history.replaceState(null, "", location.pathname);
    this.showLogin();
  },

  /** Top-bar user menu + storage warning for admins. */
  renderChrome() {
    const u = this.user;
    const menu = $$("#userMenu");
    menu.hidden = false;
    menu.innerHTML = `
      <button class="user-btn" id="userBtn" aria-haspopup="true" aria-expanded="false" aria-label="Account menu">
        <span class="avatar" aria-hidden="true">${UI.esc(UI.initials(u.full_name))}</span>
        <span class="user-text"><span class="user-name">${UI.esc(u.full_name)}</span><span class="user-role">${UI.esc(UI.roleLabel(u.role))}</span></span>
      </button>
      <div class="user-pop" id="userPop" hidden>
        <div class="user-pop-head"><strong>${UI.esc(u.full_name)}</strong>
          <span class="muted">@${UI.esc(u.username)} · ${UI.esc(UI.roleLabel(u.role))}</span></div>
        <button data-act="password">Change password</button>
        <button data-act="logout">Sign out</button>
      </div>`;
    const btn = $$("#userBtn"), pop = $$("#userPop");
    const setOpen = (open) => { pop.hidden = !open; btn.setAttribute("aria-expanded", String(open)); };
    btn.onclick = (e) => { e.stopPropagation(); setOpen(pop.hidden); };
    pop.onclick = (e) => {
      const act = e.target.closest("[data-act]");
      if (!act) return;
      setOpen(false);
      if (act.dataset.act === "logout") this.logout();
      if (act.dataset.act === "password") this.changePasswordDialog();
    };
    if (!this._outside) {
      this._outside = (e) => { const p = $$("#userPop"); if (p && !p.hidden && !e.target.closest("#userMenu")) p.hidden = true; };
      document.addEventListener("click", this._outside);
    }
    const banner = $$("#banner");
    banner.innerHTML = this.can("manage_users") && this.storage && !this.storage.persistent
      ? `<div class="banner warn" role="status"><strong>Temporary storage.</strong> Users, edits and comments are not being saved permanently
         and can disappear when the server restarts. Connect an Upstash Redis store in Vercel (see README) to keep them.</div>` : "";
  },

  changePasswordDialog() {
    Modal.open({
      title: "Change password", submitLabel: "Update password",
      fields: [
        { name: "current", label: "Current password", type: "password", required: true, autocomplete: "current-password" },
        { name: "next", label: "New password", type: "password", required: true, autocomplete: "new-password", hint: "At least 8 characters." },
        { name: "confirm", label: "Confirm new password", type: "password", required: true, autocomplete: "new-password" },
      ],
      onSubmit: async (v) => {
        if (v.next !== v.confirm) throw new Error("The new passwords do not match.");
        this.setSession(await Api.changePassword(v.current, v.next));
        UI.toast("Password updated.");
      },
    });
  },
};

/* ---------- Users page (admin) ---------- */
const UsersView = {
  async render(el) {
    el.innerHTML = UI.loading("Loading users…");
    const { users, roles } = await Api.users();
    const me = Auth.user.username;
    const roleOptions = (current) => ["admin", "editor", "viewer"].map((r) =>
      `<option value="${r}" ${r === current ? "selected" : ""}>${UI.roleLabel(r)}</option>`).join("");
    const rows = users.map((u) => `
      <tr>
        <td class="c-x" data-label="User"><div><strong>${UI.esc(u.full_name)}</strong><div class="muted">@${UI.esc(u.username)}${u.username === me ? " (you)" : ""}</div></div></td>
        <td class="c-x" data-label="Role">${u.username === me
          ? `<span class="pill">${UI.roleLabel(u.role)}</span>`
          : `<select data-role="${UI.esc(u.username)}" aria-label="Role for ${UI.esc(u.username)}">${roleOptions(u.role)}</select>`}</td>
        <td class="c-x" data-label="Status"><div class="status-group"><span class="status ${u.active ? "on" : "off"}">${u.active ? "Active" : "Disabled"}</span>${u.must_change_password ? '<span class="status warn">Password change pending</span>' : ""}</div></td>
        <td class="c-x" data-label="Last sign-in">${u.last_login ? UI.esc(UI.date(u.last_login)) : '<span class="muted">Never</span>'}</td>
        <td class="col-actions"><div class="row-actions">
          <button class="btn sm" data-reset="${UI.esc(u.username)}">Reset password</button>
          ${u.username === me ? "" : `<button class="btn sm ${u.active ? "danger-outline" : ""}" data-toggle="${UI.esc(u.username)}" data-active="${u.active}">${u.active ? "Disable" : "Enable"}</button>`}
        </div></td>
      </tr>`).join("");
    const legend = Object.entries(roles).map(([r, d]) =>
      `<li><strong>${UI.roleLabel(r)}</strong><span class="muted">${UI.esc(d)}</span></li>`).join("");
    el.innerHTML = `
      <header class="page-head"><div><h1>Users</h1><p>${users.length} account${users.length === 1 ? "" : "s"} · manage who can sign in and what they can do.</p></div>
        <button class="btn primary" id="addUser">Add user</button></header>
      <section class="card card-pad roles-card"><h2>Roles &amp; access</h2><ul class="role-list">${legend}</ul></section>
      <section class="card"><div class="table-wrap"><table class="data users-table"><thead><tr>
        <th class="th-left">User</th><th class="th-left">Role</th><th class="th-left">Status</th><th class="th-left">Last sign-in</th><th class="th-plain">Actions</th>
      </tr></thead><tbody>${rows}</tbody></table></div></section>`;

    const reload = () => this.render(el).catch((e) => { el.innerHTML = UI.error(e.message); });
    $$("#addUser", el).onclick = () => Modal.open({
      title: "Add user", submitLabel: "Create user",
      intro: "The user must choose their own password the first time they sign in.",
      fields: [
        { name: "full_name", label: "Full name", maxlength: 80 },
        { name: "username", label: "Username", required: true, maxlength: 32, hint: "3–32 characters: letters, numbers, dot, dash, underscore." },
        { name: "role", label: "Role", type: "select", value: "viewer", options: ["viewer", "editor", "admin"].map((r) => ({ value: r, label: UI.roleLabel(r) })) },
        { name: "password", label: "Temporary password", type: "password", required: true, autocomplete: "new-password", hint: "At least 8 characters." },
      ],
      onSubmit: async (v) => { await Api.createUser(v); UI.toast(`User “${v.username}” created.`); reload(); },
    });
    el.onchange = async (e) => {
      const sel = e.target.closest("[data-role]");
      if (!sel) return;
      try { await Api.updateUser(sel.dataset.role, { role: sel.value }); UI.toast("Role updated."); }
      catch (ex) { UI.toast(ex.message, "error"); }
      reload();
    };
    el.onclick = async (e) => {
      const reset = e.target.closest("[data-reset]"), toggle = e.target.closest("[data-toggle]");
      if (reset) {
        const name = reset.dataset.reset;
        Modal.open({
          title: `Reset password for @${name}`, submitLabel: "Reset password",
          intro: "They will be signed out and must choose a new password at their next sign-in.",
          fields: [{ name: "password", label: "Temporary password", type: "password", required: true, autocomplete: "new-password", hint: "At least 8 characters." }],
          onSubmit: async (v) => { await Api.updateUser(name, { password: v.password }); UI.toast("Password reset."); reload(); },
        });
      } else if (toggle) {
        const name = toggle.dataset.toggle, disable = toggle.dataset.active === "true";
        if (disable && !(await Modal.confirm({ title: `Disable @${name}?`, message: "They will be signed out immediately and cannot sign in until re-enabled.", confirmLabel: "Disable user", danger: true }))) return;
        try { await Api.updateUser(name, { active: !disable }); UI.toast(disable ? "User disabled." : "User enabled."); }
        catch (ex) { UI.toast(ex.message, "error"); }
        reload();
      }
    };
  },
};
