const $ = (s) => document.querySelector(s), $$ = (s) => document.querySelectorAll(s);

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  localStorage.setItem("fs-theme-v3", theme);
}
$$(".theme-toggle").forEach((btn) => btn.addEventListener("click", () => {
  applyTheme(document.documentElement.dataset.theme === "light" ? "dark" : "light");
}));

const sidebar = $("#sidebar"), menuBtn = $("#menu-btn"), scrim = $("#scrim");
const collapseBtn = $("#collapse-btn"), sidebarToggle = $("#sidebar-toggle");
const mobileNav = () => window.matchMedia("(max-width:980px)").matches;

function setCollapsed(collapsed) {
  document.documentElement.dataset.sidebar = collapsed ? "collapsed" : "";
  localStorage.setItem("fs-sidebar", collapsed ? "collapsed" : "open");
  const label = collapsed ? "Expand sidebar" : "Collapse sidebar";
  collapseBtn?.setAttribute("aria-expanded", String(!collapsed));
  sidebarToggle?.setAttribute("aria-label", label);
  sidebarToggle?.setAttribute("aria-expanded", String(!collapsed));
  syncNavChrome();
}
function syncNavChrome() {
  const text = collapseBtn?.querySelector("span");
  if (mobileNav()) {
    collapseBtn?.setAttribute("aria-label", "Close menu");
    if (text) text.textContent = "Close";
    return;
  }
  const collapsed = document.documentElement.dataset.sidebar === "collapsed";
  collapseBtn?.setAttribute("aria-label", collapsed ? "Expand sidebar" : "Collapse sidebar");
  if (text) text.textContent = collapsed ? "Expand" : "Collapse";
}
function setMenu(open) {
  sidebar?.classList.toggle("open", open);
  if (scrim) scrim.hidden = !open;
  menuBtn?.setAttribute("aria-expanded", String(open));
  document.body.classList.toggle("nav-open", open);
  if (open && sidebar) {
    const saved = Number(sessionStorage.getItem("fs-sidebar-scroll") || 0);
    sidebar.scrollTop = saved;
  }
}
function toggleSidebar() {
  if (mobileNav()) setMenu(!sidebar.classList.contains("open"));
  else setCollapsed(document.documentElement.dataset.sidebar !== "collapsed");
}
collapseBtn?.addEventListener("click", toggleSidebar);
sidebarToggle?.addEventListener("click", toggleSidebar);
menuBtn?.addEventListener("click", () => setMenu(!sidebar.classList.contains("open")));
scrim?.addEventListener("click", () => setMenu(false));
setCollapsed(document.documentElement.dataset.sidebar === "collapsed");
addEventListener("resize", syncNavChrome);

if (sidebar) {
  const saved = Number(sessionStorage.getItem("fs-sidebar-scroll") || document.documentElement.dataset.sidebarScroll || 0);
  const restore = () => { sidebar.scrollTop = saved; };
  restore();
  requestAnimationFrame(restore);
  addEventListener("load", restore);
  addEventListener("pageshow", restore);
  const persist = () => sessionStorage.setItem("fs-sidebar-scroll", String(sidebar.scrollTop));
  sidebar.addEventListener("scroll", persist, { passive: true });
  sidebar.querySelectorAll("a").forEach((link) => {
    link.addEventListener("pointerdown", persist);
    link.addEventListener("click", () => {
      persist();
      if (mobileNav()) setMenu(false);
    });
  });
  addEventListener("beforeunload", persist);
}

const palette = $("#palette"), paletteInput = $("#palette-input"), paletteResults = $("#palette-results");
function setPalette(open) {
  if (!palette) return;
  palette.hidden = !open;
  if (open) { paletteInput.value = ""; paletteResults.innerHTML = ""; paletteInput.focus(); }
}
$("#search-open")?.addEventListener("click", () => setPalette(true));
palette?.addEventListener("click", (e) => { if (e.target === palette) setPalette(false); });
addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette(true); }
  if (e.key === "Escape") setPalette(false);
});
paletteInput?.addEventListener("input", async () => {
  const q = paletteInput.value.trim();
  if (!q) { paletteResults.innerHTML = ""; return; }
  const hits = await fetch(`/api/search?q=${encodeURIComponent(q)}`).then((r) => r.json());
  paletteResults.innerHTML = hits.map((h) => `<a href="${h.href}"><b>${h.label}</b><div>${h.meta}</div></a>`).join("") || "<p class='empty'>No matches in stored records.</p>";
});

$$("[data-count]").forEach((el) => {
  const end = Number(el.dataset.count), dp = Number(el.dataset.decimals || 0);
  if (!Number.isFinite(end) || end === 0) return;
  let start;
  requestAnimationFrame(function tick(now) {
    start ??= now;
    const t = Math.min((now - start) / 800, 1);
    const value = end * (1 - (1 - t) ** 3);
    el.textContent = dp ? value.toFixed(dp) : Math.round(value).toLocaleString();
    if (t < 1) requestAnimationFrame(tick);
    else el.textContent = dp ? end.toFixed(dp) : Math.round(end).toLocaleString();
  });
});

const zone = $(".zone");
if (zone) {
  const input = zone.querySelector("input");
  const name = () => input.files[0] && (zone.querySelector(".filename").textContent = input.files[0].name);
  input.addEventListener("change", name);
  ["dragover", "dragenter"].forEach((e) => zone.addEventListener(e, (ev) => { ev.preventDefault(); zone.classList.add("over"); }));
  ["dragleave", "drop"].forEach((e) => zone.addEventListener(e, () => zone.classList.remove("over")));
  zone.addEventListener("drop", (ev) => { ev.preventDefault(); input.files = ev.dataTransfer.files; name(); });
}
$$("form[data-busy]").forEach((f) => f.addEventListener("submit", () => { const busy = $(".busy"); if (busy) busy.hidden = false; }));
addEventListener("pageshow", () => { const busy = $(".busy"); if (busy) busy.hidden = true; });
function bindRows(root = document) {
  root.querySelectorAll("tr[data-href]").forEach((tr) => {
    if (tr.dataset.bound) return;
    tr.dataset.bound = "1";
    tr.addEventListener("click", () => (location.href = tr.dataset.href));
  });
}
function labelTables() {
  $$("table").forEach((table) => {
    const head = table.tHead?.rows[0] || (!table.tHead ? table.rows[0] : null);
    const labels = head ? [...head.cells].map((cell) => cell.textContent.trim()) : [];
    const rows = table.tBodies.length ? [...table.tBodies].flatMap((body) => [...body.rows]) : [...table.rows].slice(1);
    rows.forEach((tr) => {
      [...tr.cells].forEach((td, i) => {
        if (!td.hasAttribute("colspan") && labels[i]) td.dataset.label = labels[i];
      });
    });
  });
  bindRows();
}
labelTables();
const liveBody = $("#live-body");
if (liveBody) new MutationObserver(labelTables).observe(liveBody, { childList: true });
bindRows();
$$(".toast button").forEach((b) => b.addEventListener("click", () => b.parentElement.remove()));

const examples = {
  risky: { type: "TRANSFER", amount: 250000, nameDest: "C555000111", step: 3, oldbalanceOrg: 250000, newbalanceOrig: 0, oldbalanceDest: 0, newbalanceDest: 0 },
  normal: { type: "PAYMENT", amount: 85.5, nameDest: "M200300400", step: 14, oldbalanceOrg: 4200, newbalanceOrig: 4114.5, oldbalanceDest: 0, newbalanceDest: 0 },
};
$$("[data-example]").forEach((b) => b.addEventListener("click", () => {
  Object.entries(examples[b.dataset.example]).forEach(([k, v]) => {
    const field = $(`[name="${k}"]`);
    if (!field) return;
    field.value = v;
  });
}));
$$("[data-fill]").forEach((b) => b.addEventListener("click", () => {
  Object.entries(JSON.parse(b.dataset.fill)).forEach(([k, v]) => {
    const field = $(`[name="${k}"]`);
    if (field) field.value = v;
  });
}));

const results = $("#results");
if (results) {
  const data = JSON.parse(results.textContent), chart = $("#chart");
  const draw = () => {
    const set = $("#f-set").value, metric = $("#f-metric").value;
    const rows = data.filter((r) => r.features === set).sort((a, b) => b[metric] - a[metric]);
    chart.replaceChildren(...rows.map((r, i) => {
      const div = document.createElement("div");
      div.className = "row" + (i ? "" : " best");
      div.innerHTML = "<span></span><div class='axis'><i></i></div><b></b>";
      div.querySelector("span").textContent = `${r.model}, ${r.imbalance.replace("_", " ")}`;
      div.querySelector("b").textContent = r[metric].toFixed(3);
      div.querySelector("i").style.width = `${r[metric] * 100}%`;
      return div;
    }));
  };
  $$("#f-set, #f-metric").forEach((s) => s.addEventListener("change", draw));
  draw();
}

function fitCanvas(canvas, height) {
  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  const width = Math.max(canvas.parentElement.clientWidth, 160);
  canvas.style.width = `${width}px`;
  canvas.style.height = `${height}px`;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const ctx = canvas.getContext("2d");
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  return { ctx, width, height };
}

function niceMax(value) {
  if (value <= 5) return 5;
  const pow = 10 ** Math.floor(Math.log10(value));
  return Math.ceil(value / pow) * pow;
}

function drawSpark(canvas, values, color) {
  const { ctx, width, height } = fitCanvas(canvas, 34);
  const pts = values.length ? values : [0, 0];
  const max = Math.max(1, ...pts);
  ctx.clearRect(0, 0, width, height);
  ctx.beginPath();
  pts.forEach((v, i) => {
    const x = (i * (width - 4)) / Math.max(pts.length - 1, 1) + 2;
    const y = height - 4 - (v / max) * (height - 10);
    i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
  });
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.8;
  ctx.stroke();
  ctx.lineTo(width - 2, height);
  ctx.lineTo(2, height);
  ctx.closePath();
  ctx.fillStyle = `${color}22`;
  ctx.fill();
}

function drawDash() {
  const raw = $("#dash-data");
  if (!raw) return;
  const data = JSON.parse(raw.textContent);
  const ink = getComputedStyle(document.body).color;
  const muted = getComputedStyle(document.documentElement).getPropertyValue("--muted").trim() || "#64748b";
  const line = getComputedStyle(document.documentElement).getPropertyValue("--line").trim() || "#e4ebf3";
  const panel = getComputedStyle(document.documentElement).getPropertyValue("--panel").trim() || "#fff";

  $$(".spark").forEach((canvas) => {
    const key = canvas.dataset.spark;
    const values = key === "flat" ? (data.spark?.total || [0, 0]).map(() => 0) : (data.spark?.[key] || []);
    drawSpark(canvas, values, canvas.dataset.color || "#2563eb");
  });

  const trend = $("#trend-chart");
  if (trend) {
    const { ctx, width, height } = fitCanvas(trend, 240);
    const pts = data.trend.length ? data.trend : [{ label: "", n: 0, alerts: 0 }];
    const max = niceMax(Math.max(1, ...pts.map((p) => p.n)));
    const left = 42, right = 12, top = 16, bottom = 32;
    const plotW = width - left - right, plotH = height - top - bottom;
    ctx.clearRect(0, 0, width, height);
    ctx.strokeStyle = line; ctx.fillStyle = muted; ctx.font = "11px Inter"; ctx.textAlign = "right";
    for (let i = 0; i <= 4; i++) {
      const y = top + (plotH * i) / 4;
      ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(width - right, y); ctx.stroke();
      ctx.fillText(String(Math.round(max - (max * i) / 4)), left - 8, y + 4);
    }
    const xy = (i, value) => [
      left + (i * plotW) / Math.max(pts.length - 1, 1),
      top + plotH - (value / max) * plotH,
    ];
    const drawLine = (key, color, fill) => {
      ctx.beginPath();
      pts.forEach((p, i) => { const [x, y] = xy(i, p[key]); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
      if (fill) {
        ctx.lineTo(left + plotW, top + plotH); ctx.lineTo(left, top + plotH); ctx.closePath();
        ctx.fillStyle = fill; ctx.fill();
        ctx.beginPath();
        pts.forEach((p, i) => { const [x, y] = xy(i, p[key]); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
      }
      ctx.strokeStyle = color; ctx.lineWidth = 2.4; ctx.stroke();
      pts.forEach((p, i) => {
        const [x, y] = xy(i, p[key]);
        ctx.beginPath(); ctx.fillStyle = "#fff"; ctx.arc(x, y, 3.4, 0, Math.PI * 2); ctx.fill();
        ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.stroke();
      });
    };
    drawLine("n", "#2563eb", "rgba(37,99,235,.12)");
    drawLine("alerts", "#ef4444");
    ctx.fillStyle = muted; ctx.textAlign = "center";
    const step = Math.max(1, Math.ceil(pts.length / 6));
    pts.forEach((p, i) => {
      if (i % step && i !== pts.length - 1) return;
      const [x] = xy(i, 0);
      ctx.fillText(p.label || p.day || "", x, height - 10);
    });
  }

  const risk = $("#risk-chart");
  if (risk) {
    const { ctx, width, height } = fitCanvas(risk, 240);
    const vals = [data.risk.LOW, data.risk.MEDIUM, data.risk.HIGH];
    const total = vals.reduce((a, b) => a + b, 0) || 1;
    const colors = ["#22c55e", "#f59e0b", "#ef4444"];
    const cx = width / 2, cy = height / 2, radius = Math.min(width, height) * 0.34;
    ctx.clearRect(0, 0, width, height);
    let a0 = -Math.PI / 2;
    vals.forEach((v, i) => {
      const a1 = a0 + (v / total) * Math.PI * 2;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.fillStyle = colors[i];
      ctx.arc(cx, cy, radius, a0, a1); ctx.closePath(); ctx.fill();
      a0 = a1;
    });
    ctx.fillStyle = panel;
    ctx.beginPath(); ctx.arc(cx, cy, radius * 0.62, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = ink; ctx.textAlign = "center";
    ctx.font = "800 22px Inter";
    ctx.fillText(`${(data.suspicious_share || 0).toFixed(1)}%`, cx, cy + 2);
    ctx.font = "600 11px Inter"; ctx.fillStyle = muted;
    ctx.fillText("Suspicious", cx, cy + 18);
  }

  const channel = $("#channel-chart");
  if (channel) {
    const { ctx, width, height } = fitCanvas(channel, 240);
    const entries = Object.entries(data.channels);
    const total = entries.reduce((sum, [, n]) => sum + n, 0) || 1;
    const maxPct = niceMax(Math.max(10, ...entries.map(([, n]) => (100 * n) / total)));
    const left = 36, right = 10, top = 18, bottom = 42;
    const plotW = width - left - right, plotH = height - top - bottom;
    const colors = {"Mobile Money":"#2563eb","Card":"#22c55e","Account":"#f59e0b","SMS":"#8b5cf6","SIM Swap":"#0ea5e9"};
    const short = {"Mobile Money":"Mobile","Card":"Card","Account":"Account","SMS":"SMS","SIM Swap":"SIM"};
    ctx.clearRect(0, 0, width, height);
    ctx.strokeStyle = line; ctx.fillStyle = muted; ctx.font = "11px Inter"; ctx.textAlign = "right";
    for (let i = 0; i <= 4; i++) {
      const y = top + (plotH * i) / 4;
      ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(width - right, y); ctx.stroke();
      ctx.fillText(`${Math.round(maxPct - (maxPct * i) / 4)}%`, left - 6, y + 4);
    }
    entries.forEach(([label, n], i) => {
      const pct = (100 * n) / total;
      const slot = plotW / entries.length;
      const bw = Math.min(36, slot * 0.55);
      const x = left + slot * i + (slot - bw) / 2;
      const bh = (pct / maxPct) * plotH;
      ctx.fillStyle = colors[label] || "#2563eb";
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(x, top + plotH - bh, bw, Math.max(bh, 0), 6);
      else ctx.rect(x, top + plotH - bh, bw, Math.max(bh, 0));
      ctx.fill();
      ctx.fillStyle = ink; ctx.textAlign = "center"; ctx.font = "700 11px Inter";
      ctx.fillText(`${pct.toFixed(1)}%`, x + bw / 2, top + plotH - bh - 6);
      ctx.fillStyle = muted; ctx.font = "11px Inter";
      ctx.fillText(short[label] || label, x + bw / 2, height - 16);
    });
  }
}
drawDash();
addEventListener("resize", drawDash);

const graphEl = $("#graph-data"), canvas = $("#network");
if (graphEl && canvas) {
  const graph = JSON.parse(graphEl.textContent);
  const drawNetwork = () => {
    const ctx = canvas.getContext("2d");
    const width = Math.max(canvas.parentElement.clientWidth - 8, 280);
    const cols = width < 520 ? 3 : 6;
    canvas.style.width = `${width}px`;
    canvas.width = width; canvas.height = Math.max(360, 90 + Math.ceil(graph.nodes.length / cols) * 90);
    canvas.style.height = `${canvas.height}px`;
    const nodes = graph.nodes.map((n, i) => ({
      ...n,
      x: 48 + (i % cols) * ((width - 80) / Math.max(cols - 1, 1)),
      y: 48 + Math.floor(i / cols) * 90,
    }));
    const byId = Object.fromEntries(nodes.map((n) => [n.id, n]));
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    graph.edges.forEach((e) => {
      const a = byId[e.from], b = byId[e.to];
      if (!a || !b) return;
      ctx.strokeStyle = "#93c5fd"; ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
    });
    nodes.forEach((n) => {
      ctx.fillStyle = n.group === "recipient" ? "#2563eb" : n.group === "flagged" ? "#e11d48" : "#0f9f8a";
      ctx.beginPath(); ctx.arc(n.x, n.y, 14, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = getComputedStyle(document.body).color;
      ctx.font = "11px Inter"; ctx.textAlign = "center";
      ctx.fillText(n.label, n.x, n.y + 28);
    });
  };
  drawNetwork();
  addEventListener("resize", drawNetwork);
}

let lastLatestId = null;
async function refreshDashboardCharts() {
  const raw = $("#dash-data");
  if (!raw) return;
  const range = new URLSearchParams(location.search).get("range");
  const dash = await fetch(`/api/dashboard${range ? `?range=${encodeURIComponent(range)}` : ""}`).then((r) => r.ok ? r.json() : null);
  if (!dash) return;
  raw.textContent = JSON.stringify(dash);
  drawDash();
  const total = (dash.risk.LOW + dash.risk.MEDIUM + dash.risk.HIGH) || 1;
  const legend = $$(".legend-list b");
  if (legend.length === 3) {
    legend[0].textContent = `${(100 * dash.risk.LOW / total).toFixed(1)}%`;
    legend[1].textContent = `${(100 * dash.risk.MEDIUM / total).toFixed(1)}%`;
    legend[2].textContent = `${(100 * dash.risk.HIGH / total).toFixed(1)}%`;
  }
}
async function refreshLive() {
  if (!document.body.classList.contains("signed-in")) return;
  try {
    const range = new URLSearchParams(location.search).get("range");
    const data = await fetch(`/api/pulse${range ? `?range=${encodeURIComponent(range)}` : ""}`).then((r) => r.ok ? r.json() : null);
    if (!data) return;
    const stamp = $("#live-updated");
    if (stamp) stamp.textContent = data.updated;
    const badge = $(".badge");
    const bell = $("a[aria-label='Notifications']");
    if (bell) {
      if (data.unread) {
        if (badge) badge.textContent = data.unread;
        else bell.insertAdjacentHTML("beforeend", `<b class="badge">${data.unread}</b>`);
      } else badge?.remove();
    }
    $$("[data-live]").forEach((el) => {
      const value = data[el.dataset.live];
      if (value === undefined || value === null) return;
      el.textContent = typeof value === "number" ? value.toLocaleString() : value;
    });
    if ($("#dash-data")) await refreshDashboardCharts();
    lastLatestId = data.latest_id;
    $$("[data-live-ms]").forEach((el) => {
      if (data.avg_ms == null) return;
      el.textContent = data.avg_ms < 1 ? "<1" : Math.round(data.avg_ms).toLocaleString();
    });
    $$("[data-ago]").forEach((el) => {
      const created = el.dataset.ago;
      if (!created) return;
      const then = Date.parse(created.replace(" ", "T") + "Z");
      if (!Number.isFinite(then)) return;
      const seconds = Math.max(Math.round((Date.now() - then) / 1000), 0);
      el.textContent = seconds < 60 ? `${seconds}s ago` : seconds < 3600 ? `${Math.floor(seconds / 60)} min ago` : seconds < 86400 ? `${Math.floor(seconds / 3600)}h ago` : `${Math.floor(seconds / 86400)}d ago`;
    });
  } catch (_) { /* keep the last truthful values on screen */ }
}
refreshLive();
setInterval(refreshLive, 5000);

function drawSeriesChart(canvas, points, color) {
  if (!canvas || !points.length) return;
  const { ctx, width, height } = fitCanvas(canvas, 220);
  const peak = Math.max(0.01, ...points);
  const max = peak <= 1 ? 1 : niceMax(peak);
  const left = 36, right = 10, top = 16, bottom = 24;
  const plotW = width - left - right, plotH = height - top - bottom;
  ctx.clearRect(0, 0, width, height);
  ctx.strokeStyle = getComputedStyle(document.documentElement).getPropertyValue("--line").trim() || "#e4ebf3";
  ctx.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--muted").trim() || "#64748b";
  ctx.font = "11px Inter"; ctx.textAlign = "right";
  for (let i = 0; i <= 4; i++) {
    const y = top + (plotH * i) / 4;
    ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(width - right, y); ctx.stroke();
    ctx.fillText((max - (max * i) / 4).toFixed(max <= 1 ? 2 : 0), left - 6, y + 4);
  }
  ctx.beginPath();
  points.forEach((v, i) => {
    const x = left + (i * plotW) / Math.max(points.length - 1, 1);
    const y = top + plotH - (v / max) * plotH;
    i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
  });
  ctx.strokeStyle = color; ctx.lineWidth = 2.2; ctx.stroke();
}
function drawBarsChart(canvas, rows, color) {
  if (!canvas || !rows.length) return;
  const { ctx, width, height } = fitCanvas(canvas, 240);
  const max = niceMax(Math.max(1, ...rows.map((r) => r.n)));
  const left = 36, right = 10, top = 18, bottom = 42;
  const plotW = width - left - right, plotH = height - top - bottom;
  const muted = getComputedStyle(document.documentElement).getPropertyValue("--muted").trim() || "#64748b";
  const line = getComputedStyle(document.documentElement).getPropertyValue("--line").trim() || "#e4ebf3";
  ctx.clearRect(0, 0, width, height);
  ctx.strokeStyle = line; ctx.fillStyle = muted; ctx.font = "11px Inter"; ctx.textAlign = "right";
  for (let i = 0; i <= 4; i++) {
    const y = top + (plotH * i) / 4;
    ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(width - right, y); ctx.stroke();
    ctx.fillText(String(Math.round(max - (max * i) / 4)), left - 6, y + 4);
  }
  rows.forEach((row, i) => {
    const slot = plotW / rows.length;
    const bw = Math.min(36, slot * 0.55);
    const x = left + slot * i + (slot - bw) / 2;
    const bh = (row.n / max) * plotH;
    ctx.fillStyle = row.color || color || "#2563eb";
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(x, top + plotH - bh, bw, Math.max(bh, 0), 6);
    else ctx.rect(x, top + plotH - bh, bw, Math.max(bh, 0));
    ctx.fill();
    if (rows.length <= 8 || i % Math.ceil(rows.length / 8) === 0) {
      ctx.fillStyle = getComputedStyle(document.body).color; ctx.textAlign = "center"; ctx.font = "700 11px Inter";
      ctx.fillText(String(row.n), x + bw / 2, Math.max(12, top + plotH - bh - 6));
      ctx.fillStyle = muted; ctx.font = "11px Inter";
      const label = String(row.label).replaceAll("_", " ");
      ctx.fillText(label.length > 10 ? label.slice(0, 9) + "…" : label, x + bw / 2, height - 16);
    }
  });
}
function drawDonutChart(canvas, rows) {
  if (!canvas || !rows.length) return;
  const { ctx, width, height } = fitCanvas(canvas, 240);
  const total = rows.reduce((sum, r) => sum + r.n, 0) || 1;
  const cx = width / 2, cy = height / 2, radius = Math.min(width, height) * 0.34;
  const panel = getComputedStyle(document.documentElement).getPropertyValue("--panel").trim() || "#fff";
  ctx.clearRect(0, 0, width, height);
  let a0 = -Math.PI / 2;
  rows.forEach((row) => {
    const a1 = a0 + (row.n / total) * Math.PI * 2;
    ctx.beginPath(); ctx.moveTo(cx, cy); ctx.fillStyle = row.color || "#2563eb";
    ctx.arc(cx, cy, radius, a0, a1); ctx.closePath(); ctx.fill();
    a0 = a1;
  });
  ctx.fillStyle = panel;
  ctx.beginPath(); ctx.arc(cx, cy, radius * 0.62, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = getComputedStyle(document.body).color; ctx.textAlign = "center";
  ctx.font = "800 22px Inter";
  ctx.fillText(String(total), cx, cy + 2);
  ctx.font = "600 11px Inter";
  ctx.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--muted").trim() || "#64748b";
  ctx.fillText("Records", cx, cy + 18);
}
function drawPageCharts() {
  const bars = $("#bars-data"), barsChart = $("#bars-chart");
  if (bars && barsChart) drawBarsChart(barsChart, JSON.parse(bars.textContent), "#2563eb");
  const donut = $("#donut-data"), donutChart = $("#donut-chart");
  if (donut && donutChart) drawDonutChart(donutChart, JSON.parse(donut.textContent));
  const shap = $("#shap-data"), shapChart = $("#shap-chart");
  if (shap && shapChart) {
    const rows = JSON.parse(shap.textContent);
    const { ctx, width, height } = fitCanvas(shapChart, Math.max(220, rows.length * 28));
    const max = Math.max(...rows.map((r) => r.importance), 0.0001);
    ctx.clearRect(0, 0, width, height);
    rows.forEach((r, i) => {
      const y = 8 + i * 28;
      ctx.fillStyle = getComputedStyle(document.body).color;
      ctx.font = "12px Inter"; ctx.textAlign = "left";
      ctx.fillText(r.label, 0, y + 12);
      ctx.fillStyle = "#dbeafe";
      ctx.fillRect(Math.min(210, width * 0.42), y, width * 0.4, 12);
      ctx.fillStyle = "#2563eb";
      ctx.fillRect(Math.min(210, width * 0.42), y, (width * 0.4) * (r.importance / max), 12);
    });
  }
  const monitor = $("#monitor-data"), scoreChart = $("#score-chart"), latencyChart = $("#latency-chart");
  if (monitor) {
    const parsed = JSON.parse(monitor.textContent);
    const rows = Array.isArray(parsed) && parsed.length && typeof parsed[0] === "number"
      ? parsed.slice().reverse().map((score) => ({ score, ms: 0 }))
      : parsed.slice().reverse();
    drawSeriesChart(scoreChart, rows.map((r) => r.score), "#e11d48");
    drawSeriesChart(latencyChart, rows.map((r) => r.ms), "#2563eb");
  }
}
drawPageCharts();
addEventListener("resize", drawPageCharts);

async function refreshLivePage() {
  const body = $("#live-body");
  if (!body) return;
  try {
    const data = await fetch("/api/live-state").then((r) => r.ok ? r.json() : null);
    if (!data) return;
    const known = new Set([...body.querySelectorAll("a")].map((a) => a.getAttribute("href")));
    data.latest.slice().reverse().forEach((r) => {
      const href = `/tx/${r.id}`;
      if (known.has(href)) return;
      const tr = document.createElement("tr");
      if (r.flagged) tr.className = "alert";
      tr.dataset.href = href;
      tr.innerHTML = `<td><a href="${href}">#${r.id}</a></td><td>${r.created}</td><td>${r.type}</td><td>${Number(r.amount).toLocaleString(undefined,{minimumFractionDigits:2})}</td><td>${Number(r.score).toFixed(3)}</td><td>${Number(r.ms).toFixed(1)} ms</td>`;
      body.prepend(tr);
    });
    labelTables();
    const alerts = $("#live-alerts");
    if (alerts && data.alerts) {
      alerts.innerHTML = data.alerts.map((e) => `<a class="stream-item" href="${e.href}"><b>${e.ref}</b><span>${e.label} · ${Math.round(e.score * 100)}</span></a>`).join("") || "<p class='empty'>No alerts in the current records.</p>";
    }
  } catch (_) { /* keep the last stored rows on screen */ }
}
if ($("#live-body")) setInterval(refreshLivePage, 5000);

const stream = $(".stream");
if (stream) for (let i = 0; i < 14; i++) {
  const lane = document.createElement("span"), drop = document.createElement("b");
  drop.style.setProperty("--d", `${3 + (i * 7) % 5}s`);
  drop.style.setProperty("--delay", `${-(i * 1.3) % 6}s`);
  if (i % 7 === 3) drop.className = "hot";
  lane.append(drop); stream.append(lane);
}
