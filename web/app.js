/* Excel Data Explorer — main application. Vanilla JS, talks to the Python API. */
const $ = (sel, root = document) => root.querySelector(sel);

const App = {
  stats: null,
  roles: {},
  view: "overview",
  q: "",
  filters: { category: "", subcategory: "" },
  cache: {},
  roleOf(column) { return Object.keys(this.roles).find((r) => this.roles[r] === column) || ""; },
  col(role) { return this.roles[role]; },
};

const ICONS = {
  overview: '<svg viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>',
  records: '<svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M9 10v10"/></svg>',
  subcategories: '<svg viewBox="0 0 24 24"><path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 13 9 5 9-5"/></svg>',
  close: '<svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg>',
};
const NAV = [["overview", "Overview"], ["records", "All Records"], ["subcategories", "Subcategories"]];
const FILTER_LABELS = { category: "Category", subcategory: "Subcategory" };
const fmt = (n) => (n == null ? "n/a" : Number(n).toLocaleString());

/** Page numbers to show, e.g. [1, "…", 4, 5, 6, "…", 12]. */
function pageWindow(page, pages) {
  const keep = new Set([1, pages, page - 1, page, page + 1]);
  if (page <= 3) [2, 3, 4].forEach((n) => keep.add(n));
  if (page >= pages - 2) [pages - 3, pages - 2, pages - 1].forEach((n) => keep.add(n));
  const nums = [...keep].filter((n) => n >= 1 && n <= pages).sort((a, b) => a - b);
  const out = [];
  nums.forEach((n, i) => { if (i && n - nums[i - 1] > 1) out.push("…"); out.push(n); });
  return out;
}

/* ---------- Results table (server-side sort + pagination) ---------- */
class ResultsTable {
  constructor(el, params, { pageSize = 25, onChange } = {}) {
    this.el = el;
    this.el.classList.add("results");
    this.params = params;
    this.sort = "";
    this.dir = "asc";
    this.page = 1;
    this.size = pageSize;
    this.onChange = onChange;
    this.ticket = 0;
    el.addEventListener("click", (e) => this.onClick(e));
    el.addEventListener("change", (e) => {
      if (e.target.matches("[data-size]")) { this.size = +e.target.value; this.page = 1; this.load({ keepPlace: true }); }
      if (e.target.matches("[data-sortsel]")) { this.sort = e.target.value; this.page = 1; this.load(); }
    });
  }
  setParams(params) { this.params = params; this.page = 1; return this.load(); }

  onClick(e) {
    const sortBtn = e.target.closest("[data-sort]");
    const pageBtn = e.target.closest("[data-page]");
    const openBtn = e.target.closest("[data-open]");
    if (sortBtn) {
      const c = sortBtn.dataset.sort;
      this.dir = this.sort === c && this.dir === "asc" ? "desc" : "asc";
      this.sort = c; this.page = 1; this.load();
    } else if (e.target.closest("[data-dirbtn]")) {
      this.dir = this.dir === "asc" ? "desc" : "asc"; this.page = 1; this.load();
    } else if (pageBtn && !pageBtn.disabled) {
      this.page = +pageBtn.dataset.page; this.refocus = true; this.load({ keepPlace: true });
    } else if (openBtn) {
      Drawer.open(+openBtn.dataset.open);
    } else if (e.target.closest("[data-retry]")) {
      this.load();
    }
  }

  /** keepPlace: user paged/resized, so keep the table on screen and scroll to its top. */
  async load({ keepPlace = false } = {}) {
    const ticket = ++this.ticket;
    const hasTable = !!this.el.querySelector("table");
    if (hasTable) {
      this.el.style.minHeight = `${this.el.offsetHeight}px`; // no layout jump while loading
      this.el.classList.add("is-loading");
    } else {
      this.el.innerHTML = UI.loading("Loading records…");
    }
    try {
      const data = await Api.records({
        ...this.params, sort: this.sort, dir: this.dir, page: this.page, page_size: this.size,
      });
      if (ticket !== this.ticket) return; // a newer request replaced this one
      if (data.total && data.page > data.pages) { this.page = data.pages; return this.load({ keepPlace }); }
      this.render(data);
      this.refocus = false;
      if (keepPlace) this.scrollToTop();
      if (this.onChange) this.onChange(data);
    } catch (err) {
      if (ticket === this.ticket) this.el.innerHTML = UI.error(err.message);
    } finally {
      if (ticket === this.ticket) { this.el.classList.remove("is-loading"); this.el.style.minHeight = ""; }
    }
  }

  scrollToTop() {
    const top = this.el.getBoundingClientRect().top;
    if (top < 80 || top > window.innerHeight * 0.6)
      window.scrollTo({ top: window.scrollY + top - 80 });
  }

  render(d) {
    if (!d.total) {
      this.el.innerHTML = UI.empty("No matching records", "Try a different search, or clear the active filters.");
      return;
    }
    const sortLabel = (c) => (this.sort === c ? (this.dir === "asc" ? "ascending" : "descending") : "none");
    const head = d.columns.map((c) => {
      const arrow = this.sort === c ? (this.dir === "asc" ? "▲" : "▼") : "";
      return `<th aria-sort="${sortLabel(c)}"><button data-sort="${UI.esc(c)}">${UI.esc(c)}<span class="arrow">${arrow}</span></button></th>`;
    }).join("") + '<th class="th-plain">Details</th>';
    const rows = d.records.map((r) => {
      const tds = d.columns.map((c) => {
        const role = App.roleOf(c);
        const v = r.fields[c];
        const inner = role === "product" && v
          ? `<button class="link-btn" data-open="${r.id}">${UI.esc(v)}</button>`
          : UI.value(role, v);
        return `<td class="c-${role || "x"}" data-label="${UI.esc(c)}">${inner}</td>`;
      }).join("");
      return `<tr>${tds}<td class="col-actions"><button class="btn sm" data-open="${r.id}">View</button></td></tr>`;
    }).join("");

    const from = (d.page - 1) * d.page_size + 1;
    const to = Math.min(d.page * d.page_size, d.total);
    const nums = pageWindow(d.page, d.pages).map((n) => n === "…"
      ? '<span class="pg-gap" aria-hidden="true">…</span>'
      : `<button class="pg pg-num ${n === d.page ? "active" : ""}" data-page="${n}" ${n === d.page ? 'aria-current="page"' : ""} aria-label="Page ${n}">${n}</button>`).join("");
    const atStart = d.page <= 1, atEnd = d.page >= d.pages;
    const sortOptions = `<option value="">Default order</option>` + d.columns.map((c) =>
      `<option value="${UI.esc(c)}" ${this.sort === c ? "selected" : ""}>${UI.esc(c)}</option>`).join("");

    this.el.innerHTML = `
      <div class="sort-mobile">
        <select data-sortsel aria-label="Sort by">${sortOptions}</select>
        <button class="btn" data-dirbtn aria-label="Toggle sort direction" ${this.sort ? "" : "disabled"}>${this.dir === "asc" ? "▲ Asc" : "▼ Desc"}</button>
      </div>
      <div class="table-wrap"><table class="data"><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div>
      <div class="pager">
        <div class="pager-info">Showing ${fmt(from)}–${fmt(to)} of ${fmt(d.total)}</div>
        <nav class="pager-nav" aria-label="Pagination">
          <button class="pg" data-page="1" ${atStart ? "disabled" : ""} aria-label="First page">«</button>
          <button class="pg" data-page="${d.page - 1}" ${atStart ? "disabled" : ""} aria-label="Previous page">‹</button>
          ${nums}
          <span class="pager-status">Page ${d.page} of ${d.pages}</span>
          <button class="pg" data-page="${d.page + 1}" ${atEnd ? "disabled" : ""} aria-label="Next page">›</button>
          <button class="pg" data-page="${d.pages}" ${atEnd ? "disabled" : ""} aria-label="Last page">»</button>
        </nav>
        <label class="pager-size">Rows per page
          <select data-size aria-label="Rows per page">${[10, 25, 50, 100].map((n) =>
            `<option ${n === d.page_size ? "selected" : ""}>${n}</option>`).join("")}</select></label>
      </div>`;
    const active = this.el.querySelector(".pg-num.active");
    if (this.refocus && active) active.focus({ preventScroll: true });
  }
}

/* ---------- Detail drawer ---------- */
const Drawer = {
  wrap: null, lastFocus: null,
  init() {
    this.wrap = $("#drawerWrap");
    this.wrap.addEventListener("click", (e) => {
      if (e.target.closest("[data-close]")) this.close();
      const rel = e.target.closest("[data-open]");
      if (rel) this.open(+rel.dataset.open);
    });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !this.wrap.hidden) this.close(); });
  },
  async open(id) {
    if (this.wrap.hidden) this.lastFocus = document.activeElement;
    this.wrap.hidden = false;
    document.body.style.overflow = "hidden";
    const box = $("#drawer");
    box.innerHTML = UI.loading("Loading record…");
    try {
      const d = await Api.record(id);
      box.innerHTML = this.render(d);
      box.scrollTop = 0;
      $("[data-close]", box).focus();
    } catch (err) {
      box.innerHTML = `<div class="drawer-head"><button class="btn" data-close>← Back to results</button></div>${UI.error(err.message)}`;
    }
  },
  close() {
    if (this.wrap.hidden) return;
    this.wrap.hidden = true;
    document.body.style.overflow = "";
    if (this.lastFocus && document.contains(this.lastFocus)) this.lastFocus.focus({ preventScroll: true });
  },
  render(d) {
    const f = d.record.fields;
    const title = f[App.col("product")] || f[App.col("founder")] || `Record ${d.record.id}`;
    const rows = d.columns.map((c) =>
      `<dt>${UI.esc(c)}</dt><dd>${UI.value(App.roleOf(c), f[c], { full: true })}</dd>`).join("");
    const related = d.same_founder.length ? `
      <h3>Other records by this founder (${d.same_founder.length})</h3>
      <div class="related">${d.same_founder.map((r) => `
        <button data-open="${r.id}"><strong>${UI.esc(r.fields[App.col("product")] || "(No product name)")}</strong><br>
        <span class="muted">${UI.esc(r.fields[App.col("category")] || "—")} › ${UI.esc(r.fields[App.col("subcategory")] || "—")}</span></button>`).join("")}
      </div>` : "";
    return `
      <div class="drawer-head"><button class="btn" data-close>← Back to results</button></div>
      <div class="drawer-body">
        <p class="muted">Excel row ${d.record.id}</p>
        <h2>${UI.esc(title)}</h2>
        <dl class="kv">${rows}</dl>${related}
      </div>`;
  },
};

const cached = (key, loader) => (App.cache[key] ||= loader());

/* ---------- Views ---------- */
const Views = {
  async overview(el) {
    el.innerHTML = UI.loading();
    const cats = await cached("cats", () => Api.categories());
    const c = App.stats.cards;
    const cards = [
      ["Total Records", c.total_records], ["Categories", c.total_categories],
      ["Subcategories", c.total_subcategories], ["Products", c.total_products],
      ["Founders", c.total_founders], ["Records with Email", c.records_with_email],
      ["Records with Phone", c.records_with_phone],
    ];
    const max = Math.max(...cats.categories.map((x) => x.count), 1);
    const bars = [...cats.categories].sort((a, b) => b.count - a.count).map((x) => `
      <button class="bar-row" data-cat="${UI.esc(x.name)}" title="Show ${UI.esc(x.name)} records">
        <span class="name">${UI.esc(x.name)}</span><span class="bar"><i style="width:${(x.count / max) * 100}%"></i></span>
        <span class="c">${x.count}</span></button>`).join("");
    const blanks = Object.entries(App.stats.blank_counts).map(([k, v]) =>
      `<tr><td>${UI.esc(k)}</td><td>${v} of ${c.total_records}</td></tr>`).join("");
    el.innerHTML = `
      <header class="page-head"><div><h1>Overview</h1>
        <p>Summary of <strong>${UI.esc(App.stats.source_file)}</strong> (sheet “${UI.esc(App.stats.sheet_name)}”)</p></div></header>
      <div class="stats">${cards.map(([l, n]) =>
        `<div class="card stat"><div class="label">${l}</div><div class="num">${fmt(n)}</div></div>`).join("")}</div>
      <div class="grid-2">
        <section class="card card-pad"><h2>Records per category</h2>${bars}
          <p class="note">Categories that differ only by spacing or letter case are counted together.</p></section>
        <section class="card card-pad"><h2>Blank cells per column</h2>
          <table class="mini-table"><tbody>${blanks}</tbody></table>
          <p class="note">Counted from the workbook as-is; nothing is filled in.</p></section>
      </div>`;
    el.onclick = (e) => {
      const b = e.target.closest("[data-cat]");
      if (b) { App.filters = { category: b.dataset.cat, subcategory: "" }; navigate("records"); }
    };
  },

  async records(el) {
    el.innerHTML = `
      <header class="page-head"><div><h1>All Records</h1>
        <p id="recCount">Browse, search, sort and filter every row.</p></div></header>
      <div class="card filters">
        <select id="fCat" aria-label="Category"><option value="">All categories</option></select>
        <select id="fSub" aria-label="Subcategory"><option value="">All subcategories</option></select>
        <span class="spacer"></span>
        <button class="btn" id="resetAll">Clear search &amp; filters</button>
      </div>
      <div class="chips" id="chips"></div>
      <section class="card" id="tbl"></section>`;
    const fCat = $("#fCat"), fSub = $("#fSub");
    const cats = await cached("cats", () => Api.categories());
    fCat.insertAdjacentHTML("beforeend", cats.categories.map((x) =>
      `<option value="${UI.esc(x.name)}">${UI.esc(x.name)} (${x.count})</option>`).join(""));
    fCat.value = App.filters.category;
    const loadSubs = async () => {
      let subs;
      try { subs = await Api.subcategories(App.filters.category); } catch { return; }
      fSub.innerHTML = `<option value="">All subcategories</option>` + subs.subcategories.map((x) =>
        `<option value="${UI.esc(x.name)}">${UI.esc(x.name)} (${x.count})</option>`).join("");
      fSub.value = App.filters.subcategory;
    };
    await loadSubs();

    const table = new ResultsTable($("#tbl"), {}, {
      onChange: (d) => { $("#recCount").textContent = `${fmt(d.total)} matching record${d.total === 1 ? "" : "s"}`; },
    });
    const refresh = () => { renderChips(); table.setParams({ q: App.q, ...App.filters }); };
    Views._refreshRecords = refresh;
    fCat.onchange = async () => { App.filters.category = fCat.value; App.filters.subcategory = ""; await loadSubs(); refresh(); };
    fSub.onchange = () => { App.filters.subcategory = fSub.value; refresh(); };
    $("#resetAll").onclick = async () => {
      setSearch(""); App.filters = { category: "", subcategory: "" }; fCat.value = "";
      await loadSubs(); refresh();
    };
    $("#chips").onclick = async (e) => {
      const b = e.target.closest("[data-clear]");
      if (!b) return;
      if (b.dataset.clear === "q") setSearch("");
      else { App.filters[b.dataset.clear] = ""; if (b.dataset.clear === "category") fCat.value = ""; }
      await loadSubs(); refresh();
    };
    refresh();
  },

  subcategories: (el) => subcategoryExplorer(el),
};

/** Subcategory list (left) + matching records (right). */
async function subcategoryExplorer(el) {
  const ctx = { category: "", selected: "" };
  el.innerHTML = `
    <header class="page-head"><div><h1>Subcategories</h1>
      <p>Pick a subcategory to see its records.</p></div></header>
    <div class="explorer">
      <section class="card list-panel">
        <div class="panel-tools">
          <select id="exCat" aria-label="Filter by category"><option value="">All categories</option></select>
          <input class="input" id="exFilter" type="search" placeholder="Filter subcategories…" aria-label="Filter subcategory list">
        </div>
        <div class="list" id="exList">${UI.loading()}</div>
      </section>
      <section class="card" id="exResult"></section>
    </div>`;
  const listEl = $("#exList"), resEl = $("#exResult");
  let items = [];
  const placeholder = () => {
    resEl.innerHTML = UI.empty("No subcategory selected", "Choose a subcategory from the list to display its records.");
  };
  const drawList = () => {
    const f = $("#exFilter").value.trim().toLowerCase();
    const shown = items.filter((i) => i.name.toLowerCase().includes(f));
    listEl.innerHTML = shown.length ? shown.map((i) => `
      <button data-name="${UI.esc(i.name)}" class="${i.name === ctx.selected ? "active" : ""}">
        <span>${UI.esc(i.name)}</span><span class="count">${i.count}</span></button>`).join("")
      : UI.empty("No subcategories match", "Change the list filter.");
  };
  const loadList = async () => {
    listEl.innerHTML = UI.loading();
    try { items = (await Api.subcategories(ctx.category)).subcategories; drawList(); }
    catch (err) { listEl.innerHTML = UI.error(err.message); }
  };
  const select = (name) => {
    ctx.selected = name;
    drawList();
    if (!name) return placeholder();
    resEl.innerHTML = `<div class="result-head"><h2>${UI.esc(name)}</h2><span class="muted" id="exCount"></span>
      <span class="spacer"></span><button class="btn" id="exClear">Clear selection</button></div><div id="exBody"></div>`;
    $("#exClear").onclick = () => select("");
    new ResultsTable($("#exBody"), { category: ctx.category, subcategory: name }, {
      onChange: (d) => { $("#exCount").textContent = `${fmt(d.total)} record${d.total === 1 ? "" : "s"}`; },
    }).load();
    if (window.innerWidth <= 1024) resEl.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  listEl.onclick = (e) => {
    const b = e.target.closest("[data-name]");
    if (b) select(b.dataset.name);
    else if (e.target.closest("[data-retry]")) loadList();
  };
  $("#exFilter").oninput = drawList;
  const cats = await cached("cats", () => Api.categories());
  $("#exCat").insertAdjacentHTML("beforeend", cats.categories.map((x) =>
    `<option value="${UI.esc(x.name)}">${UI.esc(x.name)}</option>`).join(""));
  $("#exCat").onchange = async (e) => { ctx.category = e.target.value; ctx.selected = ""; placeholder(); await loadList(); };
  placeholder();
  await loadList();
}

function renderChips() {
  const chips = [];
  if (App.q) chips.push(["q", `Search: “${App.q}”`]);
  Object.entries(App.filters).forEach(([k, v]) => v && chips.push([k, `${FILTER_LABELS[k]}: ${v}`]));
  $("#chips").innerHTML = chips.map(([k, t]) =>
    `<span class="chip"><span>${UI.esc(t)}</span><button data-clear="${k}" aria-label="Remove ${UI.esc(t)}">${ICONS.close}</button></span>`).join("");
}

/* ---------- Search box ---------- */
let searchTimer;
function setSearch(value) {
  App.q = value;
  $("#globalSearch").value = value;
  $("#clearSearch").hidden = !value;
}
function onSearchInput() {
  const v = $("#globalSearch").value;
  $("#clearSearch").hidden = !v;
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    App.q = v.trim();
    if (App.view !== "records") navigate("records");
    else Views._refreshRecords();
  }, 250);
}

/* ---------- Navigation ---------- */
function navigate(view) {
  if (location.hash !== `#/${view}`) location.hash = `#/${view}`;
  else render();
}
async function render() {
  const view = location.hash.replace("#/", "") || "overview";
  App.view = Views[view] ? view : "overview"; // removed tabs fall back to Overview
  document.body.classList.remove("menu-open");
  $("#nav").innerHTML = NAV.map(([id, label]) =>
    `<button data-view="${id}" class="${id === App.view ? "active" : ""}" ${id === App.view ? 'aria-current="page"' : ""}>${ICONS[id]}<span>${label}</span></button>`).join("");
  const el = $("#view");
  el.onclick = null;
  Drawer.close();
  window.scrollTo({ top: 0 });
  try {
    await Views[App.view](el);
  } catch (err) {
    el.innerHTML = UI.error(err.message);
    el.onclick = (e) => { if (e.target.closest("[data-retry]")) render(); };
  }
}

async function start() {
  Drawer.init();
  $("#nav").onclick = (e) => { const b = e.target.closest("[data-view]"); if (b) navigate(b.dataset.view); };
  $("#globalSearch").addEventListener("input", onSearchInput);
  $("#clearSearch").onclick = () => { setSearch(""); if (App.view === "records") Views._refreshRecords(); $("#globalSearch").focus(); };
  $("#menuBtn").onclick = () => document.body.classList.toggle("menu-open");
  $("#scrim").onclick = () => document.body.classList.remove("menu-open");
  window.addEventListener("hashchange", render);
  $("#view").innerHTML = UI.loading("Loading workbook data…");
  try {
    App.stats = await Api.stats();
    App.roles = App.stats.roles;
    $("#sourceNote").textContent = `Source: ${App.stats.source_file}`;
  } catch (err) {
    $("#view").innerHTML = UI.error(err.message);
    $("#view").onclick = (e) => { if (e.target.closest("[data-retry]")) location.reload(); };
    return;
  }
  render();
}
start();
