/* Excel Data Explorer — main application. Vanilla JS, talks to the Python API. */
const $ = (sel, root = document) => root.querySelector(sel);

const App = {
  stats: null,
  roles: {},
  view: "overview",
  q: "",
  filters: { category: "", subcategory: "", product: "", founder: "" },
  token: 0,
  table: null,
  cache: {},

  roleOf(column) {
    return Object.keys(this.roles).find((r) => this.roles[r] === column) || "";
  },
  col(role) { return this.roles[role]; },
};

const NAV = [
  ["overview", "Overview"],
  ["records", "All Records"],
  ["categories", "Categories"],
  ["subcategories", "Subcategories"],
  ["products", "Products"],
  ["founders", "Founders"],
];
const FILTER_LABELS = { category: "Category", subcategory: "Subcategory", product: "Product", founder: "Founder" };
const fmt = (n) => (n == null ? "n/a" : Number(n).toLocaleString());

/* ---------- Results table (server-side sort + pagination) ---------- */
class ResultsTable {
  constructor(el, params, { pageSize = 25, onChange } = {}) {
    this.el = el;
    this.params = params;
    this.sort = "";
    this.dir = "asc";
    this.page = 1;
    this.size = pageSize;
    this.onChange = onChange;
    el.addEventListener("click", (e) => this.onClick(e));
    el.addEventListener("change", (e) => {
      if (e.target.matches("[data-size]")) { this.size = +e.target.value; this.page = 1; this.load(); }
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
    } else if (pageBtn && !pageBtn.disabled) {
      this.page = +pageBtn.dataset.page; this.load();
    } else if (openBtn) {
      Drawer.open(+openBtn.dataset.open);
    } else if (e.target.closest("[data-retry]")) {
      this.load();
    }
  }

  async load() {
    const ticket = ++this.ticket || (this.ticket = 1);
    this.el.innerHTML = UI.loading("Loading records…");
    try {
      const data = await Api.records({
        ...this.params, sort: this.sort, dir: this.dir, page: this.page, page_size: this.size,
      });
      if (ticket !== this.ticket) return; // a newer request replaced this one
      if (data.page > data.pages && data.total) { this.page = data.pages; return this.load(); }
      this.render(data);
      if (this.onChange) this.onChange(data);
    } catch (err) {
      if (ticket === this.ticket) this.el.innerHTML = UI.error(err.message);
    }
  }

  render(d) {
    if (!d.total) {
      this.el.innerHTML = UI.empty("No matching records",
        "Try a different search, or clear the active filters.");
      return;
    }
    const head = d.columns.map((c) => {
      const arrow = this.sort === c ? (this.dir === "asc" ? "▲" : "▼") : "";
      return `<th aria-sort="${this.sort === c ? (this.dir === "asc" ? "ascending" : "descending") : "none"}">
        <button data-sort="${UI.esc(c)}">${UI.esc(c)}<span class="arrow">${arrow}</span></button></th>`;
    }).join("") + "<th>Details</th>";
    const rows = d.records.map((r) => {
      const tds = d.columns.map((c) => {
        const role = App.roleOf(c);
        const v = r.fields[c];
        if (role === "product" && v)
          return `<td><button class="link-btn" data-open="${r.id}">${UI.esc(v)}</button></td>`;
        return `<td>${UI.value(role, v)}</td>`;
      }).join("");
      return `<tr>${tds}<td><button class="btn" data-open="${r.id}">View</button></td></tr>`;
    }).join("");
    const from = (d.page - 1) * d.page_size + 1;
    const to = Math.min(d.page * d.page_size, d.total);
    this.el.innerHTML = `
      <div class="table-wrap"><table class="data"><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div>
      <div class="pager">
        <span class="muted">Showing ${fmt(from)}–${fmt(to)} of ${fmt(d.total)}</span>
        <span class="spacer"></span>
        <label class="muted">Rows per page
          <select data-size>${[10, 25, 50, 100].map((n) =>
            `<option ${n === d.page_size ? "selected" : ""}>${n}</option>`).join("")}</select></label>
        <button class="btn" data-page="${d.page - 1}" ${d.page <= 1 ? "disabled" : ""}>‹ Prev</button>
        <span>Page ${d.page} of ${d.pages}</span>
        <button class="btn" data-page="${d.page + 1}" ${d.page >= d.pages ? "disabled" : ""}>Next ›</button>
      </div>`;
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
    this.lastFocus = document.activeElement;
    this.wrap.hidden = false;
    const box = $("#drawer");
    box.innerHTML = UI.loading("Loading record…");
    try {
      const d = await Api.record(id);
      box.innerHTML = this.render(d);
      $("[data-close]", box).focus();
    } catch (err) {
      box.innerHTML = `<div class="drawer-head"><button class="btn" data-close>← Back to results</button></div>${UI.error(err.message)}`;
    }
  },
  close() {
    this.wrap.hidden = true;
    if (this.lastFocus && document.contains(this.lastFocus)) this.lastFocus.focus();
  },
  render(d) {
    const f = d.record.fields;
    const title = f[App.col("product")] || f[App.col("founder")] || `Record ${d.record.id}`;
    const rows = d.columns.map((c) =>
      `<dt>${UI.esc(c)}</dt><dd>${UI.value(App.roleOf(c), f[c], { full: true })}</dd>`).join("");
    const related = d.same_founder.length ? `
      <h3 style="margin-top:24px">Other records by this founder (${d.same_founder.length})</h3>
      <div class="related">${d.same_founder.map((r) => `
        <button data-open="${r.id}"><strong>${UI.esc(r.fields[App.col("product")] || "(No product name)")}</strong><br>
        <span class="muted">${UI.esc(r.fields[App.col("category")] || "")} › ${UI.esc(r.fields[App.col("subcategory")] || "")}</span></button>`).join("")}
      </div>` : "";
    return `
      <div class="drawer-head"><button class="btn" data-close>← Back to results</button></div>
      <div class="drawer-body">
        <p class="muted" style="margin:0 0 4px">Excel row ${d.record.id}</p>
        <h2 style="margin-bottom:16px">${UI.esc(title)}</h2>
        <dl class="kv">${rows}</dl>${related}
      </div>`;
  },
};

/* ---------- Shared bits ---------- */
function recordCards(records, columns) {
  return `<div class="cards">${records.map((r) => {
    const f = r.fields;
    const rows = columns
      .filter((c) => App.roleOf(c) !== "product")
      .map((c) => `<dt>${UI.esc(c)}</dt><dd>${UI.value(App.roleOf(c), f[c])}</dd>`).join("");
    return `<article class="rec-card">
      <h3>${f[App.col("product")] ? UI.esc(f[App.col("product")]) : '<span class="muted">(No product name)</span>'}</h3>
      <div class="sub">Excel row ${r.id}</div>
      <dl class="kv">${rows}</dl>
      <button class="btn" style="margin-top:12px" data-open="${r.id}">View full details</button></article>`;
  }).join("")}</div>`;
}

function cached(key, loader) {
  return (App.cache[key] ||= loader());
}

/* ---------- Views ---------- */
const Views = {
  async overview(el) {
    el.innerHTML = UI.loading();
    const [cats] = await Promise.all([cached("cats", () => Api.categories())]);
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
        <span>${UI.esc(x.name)}</span><span class="bar"><i style="width:${(x.count / max) * 100}%"></i></span>
        <span class="c">${x.count}</span></button>`).join("");
    const blanks = Object.entries(App.stats.blank_counts).map(([k, v]) =>
      `<tr><td>${UI.esc(k)}</td><td>${v} of ${c.total_records}</td></tr>`).join("");
    el.innerHTML = `
      <div class="page-head"><div><h1>Overview</h1>
        <p>Live summary of <strong>${UI.esc(App.stats.source_file)}</strong> (sheet “${UI.esc(App.stats.sheet_name)}”)</p></div></div>
      <div class="stats">${cards.map(([l, n]) => `<div class="card stat"><div class="label">${l}</div><div class="num">${fmt(n)}</div></div>`).join("")}</div>
      <div class="grid-2">
        <section class="card card-pad"><h2>Records per category</h2>${bars}
          <p class="note">Categories that differ only by spacing or letter case are counted together.</p></section>
        <section class="card card-pad"><h2>Blank cells per column</h2>
          <table class="mini-table"><tbody>${blanks}</tbody></table>
          <p class="note">Counted from the workbook as-is; nothing is filled in.</p></section>
      </div>`;
    el.onclick = (e) => {
      const b = e.target.closest("[data-cat]");
      if (b) { App.filters = { category: b.dataset.cat, subcategory: "", product: "", founder: "" }; navigate("records"); }
    };
  },

  async records(el) {
    el.innerHTML = `
      <div class="page-head"><div><h1>All Records</h1><p id="recCount" class="muted">Browse, search, sort and filter every row.</p></div></div>
      <div class="toolbar">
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
    await loadSubs().catch(() => {});

    const table = (App.table = new ResultsTable($("#tbl"), {}, {
      onChange: (d) => { $("#recCount").textContent = `${fmt(d.total)} matching record${d.total === 1 ? "" : "s"}`; },
    }));
    const refresh = () => {
      renderChips();
      table.setParams({ q: App.q, ...App.filters });
    };
    Views._refreshRecords = refresh;
    fCat.onchange = async () => { App.filters.category = fCat.value; App.filters.subcategory = ""; await loadSubs().catch(() => {}); refresh(); };
    fSub.onchange = () => { App.filters.subcategory = fSub.value; refresh(); };
    $("#resetAll").onclick = () => { setSearch(""); App.filters = { category: "", subcategory: "", product: "", founder: "" }; fCat.value = ""; loadSubs().then(refresh); };
    $("#chips").onclick = (e) => {
      const b = e.target.closest("[data-clear]");
      if (!b) return;
      if (b.dataset.clear === "q") setSearch("");
      else { App.filters[b.dataset.clear] = ""; if (b.dataset.clear === "category") fCat.value = ""; }
      loadSubs().then(refresh);
    };
    refresh();
  },

  categories: (el) => explorer(el, {
    title: "Category Explorer", noun: "category", filterKey: "category",
    load: async () => (await Api.categories()).categories,
    result: "table",
  }),
  subcategories: (el) => explorer(el, {
    title: "Subcategory Explorer", noun: "subcategory", filterKey: "subcategory",
    load: async (ctx) => (await Api.subcategories(ctx.category)).subcategories,
    result: "table", categoryFilter: true,
  }),
  products: (el) => explorer(el, {
    title: "Product Explorer", noun: "product", filterKey: "product",
    load: async () => (await Api.products()).products, result: "cards", openSingle: true,
    note: "Records without a product name are not listed here; find them in All Records.",
  }),
  founders: (el) => explorer(el, {
    title: "Founder Explorer", noun: "founder", filterKey: "founder",
    load: async () => (await Api.founders()).founders, result: "cards",
  }),
};

/** Generic list (left) + results (right) layout used by the four explorers. */
async function explorer(el, cfg) {
  const ctx = { category: "", selected: "" };
  el.innerHTML = `
    <div class="page-head"><div><h1>${cfg.title}</h1>
      <p id="exSub" class="muted">Pick a ${cfg.noun} to see its records.</p></div></div>
    <div class="explorer">
      <section class="card list-panel">
        ${cfg.categoryFilter ? `<div class="list-head">Filter by category</div>
          <select id="exCat" style="margin:8px 12px 0"><option value="">All categories</option></select>` : ""}
        <input class="field-input" id="exFilter" type="search" placeholder="Filter ${cfg.noun}s…" aria-label="Filter ${cfg.noun} list">
        <div class="list" id="exList">${UI.loading()}</div>
      </section>
      <section class="card" id="exResult"></section>
    </div>`;
  const listEl = $("#exList"), resEl = $("#exResult");
  let items = [];
  const placeholder = () => {
    resEl.innerHTML = UI.empty(`No ${cfg.noun} selected`, `Choose a ${cfg.noun} from the list to display its records.`);
  };
  const drawList = () => {
    const f = $("#exFilter").value.trim().toLowerCase();
    const shown = items.filter((i) => i.name.toLowerCase().includes(f));
    listEl.innerHTML = shown.length ? shown.map((i) => `
      <button data-name="${UI.esc(i.name)}" class="${i.name === ctx.selected ? "active" : ""}">
        <span>${UI.esc(i.name)}</span><span class="count">${i.count}</span></button>`).join("")
      : UI.empty(`No ${cfg.noun}s match`, "Change the list filter.");
  };
  const loadList = async () => {
    listEl.innerHTML = UI.loading();
    try { items = await cfg.load(ctx); drawList(); }
    catch (err) { listEl.innerHTML = UI.error(err.message); }
  };
  const select = async (name) => {
    ctx.selected = name;
    drawList();
    if (!name) { $("#exSub").textContent = `Pick a ${cfg.noun} to see its records.`; return placeholder(); }
    const params = { category: ctx.category, [cfg.filterKey]: name };
    resEl.innerHTML = `<div class="result-head"><h2>${UI.esc(name)}</h2><span class="muted" id="exCount"></span>
      <span class="spacer"></span><button class="btn" id="exClear">Clear selection</button></div><div id="exBody"></div>`;
    $("#exClear").onclick = () => select("");
    const body = $("#exBody");
    if (cfg.result === "table") {
      new ResultsTable(body, params, { onChange: (d) => { $("#exCount").textContent = `${fmt(d.total)} record${d.total === 1 ? "" : "s"}`; } }).load();
    } else {
      body.innerHTML = UI.loading();
      try {
        const d = await Api.records({ ...params, page_size: 200 });
        $("#exCount").textContent = `${fmt(d.total)} record${d.total === 1 ? "" : "s"}`;
        body.innerHTML = d.total ? recordCards(d.records, d.columns) : UI.empty("No records");
        if (cfg.openSingle && d.total === 1) Drawer.open(d.records[0].id);
      } catch (err) { body.innerHTML = UI.error(err.message); }
    }
  };
  listEl.onclick = (e) => {
    const b = e.target.closest("[data-name]");
    if (b) select(b.dataset.name);
    else if (e.target.closest("[data-retry]")) loadList();
  };
  resEl.addEventListener("click", (e) => {
    const o = e.target.closest("[data-open]");
    if (o && !e.target.closest(".table-wrap, .pager")) Drawer.open(+o.dataset.open);
  });
  $("#exFilter").oninput = drawList;
  if (cfg.categoryFilter) {
    const cats = await cached("cats", () => Api.categories());
    $("#exCat").insertAdjacentHTML("beforeend", cats.categories.map((x) =>
      `<option value="${UI.esc(x.name)}">${UI.esc(x.name)}</option>`).join(""));
    $("#exCat").onchange = async (e) => { ctx.category = e.target.value; ctx.selected = ""; placeholder(); await loadList(); };
  }
  placeholder();
  await loadList();
}

function renderChips() {
  const chips = [];
  if (App.q) chips.push(["q", `Search: “${App.q}”`]);
  Object.entries(App.filters).forEach(([k, v]) => v && chips.push([k, `${FILTER_LABELS[k]}: ${v}`]));
  $("#chips").innerHTML = chips.map(([k, t]) =>
    `<span class="chip">${UI.esc(t)}<button data-clear="${k}" aria-label="Remove filter">✕</button></span>`).join("");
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
  App.view = Views[view] ? view : "overview";
  document.body.classList.remove("menu-open");
  $("#nav").innerHTML = NAV.map(([id, label]) =>
    `<button data-view="${id}" class="${id === App.view ? "active" : ""}">${label}</button>`).join("");
  const el = $("#view");
  el.onclick = null;
  Drawer.wrap.hidden = true;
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
