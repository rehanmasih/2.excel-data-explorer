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

  /** Render one cell value; role decides whether it becomes a link. */
  function value(role, v, { full = false } = {}) {
    if (v == null || v === "") return BLANK;
    if (role === "email" && /^[^\s@]+@[^\s@]+$/.test(v))
      return `<a href="mailto:${esc(v)}">${esc(v)}</a>`;
    if (role === "phone" && /\d/.test(v))
      return `<a href="tel:${esc(v.replace(/[^\d+]/g, ""))}">${esc(v)}</a>`;
    if (role === "link") {
      const u = safeUrl(v);
      if (u) {
        const shown = full ? v : v.replace(/^https?:\/\/(www\.)?/, "");
        return `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(shown)}</a>`;
      }
    }
    return esc(v);
  }

  const loading = (text = "Loading…") =>
    `<div class="state"><div class="spinner" role="status"></div><p>${esc(text)}</p></div>`;
  const empty = (title, hint = "") =>
    `<div class="state"><div class="state-icon">∅</div><h3>${esc(title)}</h3><p>${esc(hint)}</p></div>`;
  const error = (msg) =>
    `<div class="state error"><div class="state-icon">!</div><h3>Something went wrong</h3>
     <p>${esc(msg)}</p><button class="btn" data-retry>Try again</button></div>`;

  return { esc, value, loading, empty, error, BLANK };
})();
