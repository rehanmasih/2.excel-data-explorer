/* Small HTML-building helpers. All user data goes through esc(). */
const UI = (() => {
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const BLANK = '<span class="blank" title="Blank in the Excel file">—</span>';

  function safeUrl(v) {
    try {
      const u = new URL(v);
      return ["http:", "https:"].includes(u.protocol) ? u.href : null;
    } catch { return null; }
  }

  /** Render one value. `full` = details panel (no shortening, no pills). */
  function value(role, v, { full = false } = {}) {
    if (v == null || v === "") return BLANK;
    const cls = full ? "wrap" : "trunc";
    if (role === "email" && /^[^\s@]+@[^\s@]+$/.test(v))
      return `<a class="${cls} trunc-email" href="mailto:${esc(v)}" title="${esc(v)}">${esc(v)}</a>`;
    if (role === "phone" && /\d/.test(v))
      return `<a class="nowrap" href="tel:${esc(v.replace(/[^\d+]/g, ""))}">${esc(v)}</a>`;
    if (role === "link") {
      const u = safeUrl(v);
      if (u) {
        const shown = full ? v : v.replace(/^https?:\/\/(www\.)?/, "");
        return `<a class="${cls} trunc-link" href="${esc(u)}" target="_blank" rel="noopener noreferrer" title="${esc(v)}">${esc(shown)}</a>`;
      }
    }
    if (role === "category" && !full) return `<span class="pill">${esc(v)}</span>`;
    return esc(v);
  }

  const loading = (text = "Loading…") =>
    `<div class="state"><div class="spinner" role="status" aria-label="Loading"></div><p>${esc(text)}</p></div>`;
  const empty = (title, hint = "") =>
    `<div class="state"><div class="state-icon"><svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg></div>
     <h3>${esc(title)}</h3>${hint ? `<p>${esc(hint)}</p>` : ""}</div>`;
  const error = (msg) =>
    `<div class="state error"><div class="state-icon"><svg viewBox="0 0 24 24"><path d="M12 8v5M12 16.5v.01"/><circle cx="12" cy="12" r="9"/></svg></div>
     <h3>Something went wrong</h3><p>${esc(msg)}</p><button class="btn" data-retry>Try again</button></div>`;

  return { esc, value, loading, empty, error, BLANK };
})();
