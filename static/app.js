const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
const $ = (s) => document.querySelector(s), $$ = (s) => document.querySelectorAll(s);

// Numbers count up once
$$("[data-count]").forEach((el) => {
  const end = Number(el.dataset.count), dp = Number(el.dataset.decimals || 0);
  if (still || !end) return;
  let start;
  requestAnimationFrame(function tick(now) {
    start ??= now;
    const t = Math.min((now - start) / 900, 1);
    el.textContent = (end * (1 - (1 - t) ** 3)).toFixed(dp);
    if (t < 1) requestAnimationFrame(tick);
  });
});

// Hover or focus a bar on the tape to read it
$$(".tape a").forEach((a) => {
  const show = () => ($(".tip").textContent = a.dataset.tip);
  a.addEventListener("mouseenter", show);
  a.addEventListener("focus", show);
});

// Drag and drop upload
const zone = $(".zone");
if (zone) {
  const input = zone.querySelector("input");
  const name = () => input.files[0] && (zone.querySelector(".filename").textContent = input.files[0].name);
  input.addEventListener("change", name);
  ["dragover", "dragenter"].forEach((e) => zone.addEventListener(e, (ev) => { ev.preventDefault(); zone.classList.add("over"); }));
  ["dragleave", "drop"].forEach((e) => zone.addEventListener(e, () => zone.classList.remove("over")));
  zone.addEventListener("drop", (ev) => { ev.preventDefault(); input.files = ev.dataTransfer.files; name(); });
}

// Loading screen while the server scores
$$("form[data-busy]").forEach((f) => f.addEventListener("submit", () => ($(".busy").hidden = false)));
addEventListener("pageshow", () => ($(".busy").hidden = true));

// Table search and clickable rows
$("#search")?.addEventListener("input", (e) => {
  const q = e.target.value.toLowerCase();
  $$("#txs tbody tr[data-href]").forEach((tr) => (tr.hidden = !tr.textContent.toLowerCase().includes(q)));
});
$$("tr[data-href]").forEach((tr) => tr.addEventListener("click", () => (location.href = tr.dataset.href)));

// Messages
$$(".toast button").forEach((b) => b.addEventListener("click", () => b.parentElement.remove()));

// Example transactions
const examples = {
  risky: { type: "TRANSFER", amount: 250000, nameDest: "C555000111", step: 3, oldbalanceOrg: 250000, newbalanceOrig: 0, oldbalanceDest: 0, newbalanceDest: 0 },
  normal: { type: "PAYMENT", amount: 85.5, nameDest: "M200300400", step: 14, oldbalanceOrg: 4200, newbalanceOrig: 4114.5, oldbalanceDest: 0, newbalanceDest: 0 },
};
$$("[data-example]").forEach((b) => b.addEventListener("click", () => {
  Object.entries(examples[b.dataset.example]).forEach(([k, v]) => {
    const field = $(`[name="${k}"]`);
    if (!field) return;
    field.value = v;
    field.classList.remove("filled"); void field.offsetWidth; field.classList.add("filled");
  });
}));

// Model comparison chart
const data = $("#results");
if (data) {
  const results = JSON.parse(data.textContent), chart = $("#chart");
  const draw = () => {
    const set = $("#f-set").value, metric = $("#f-metric").value;
    const rows = results.filter((r) => r.features === set).sort((a, b) => b[metric] - a[metric]);
    chart.replaceChildren(...rows.map((r, i) => {
      const div = document.createElement("div");
      div.className = "row" + (i ? "" : " best");
      div.innerHTML = '<span></span><div class="axis"><i style="width:0"></i></div><b></b>';
      div.querySelector("span").textContent = `${r.model}, ${r.imbalance.replace("_", " ")}`;
      div.querySelector("b").textContent = r[metric].toFixed(3);
      requestAnimationFrame(() => requestAnimationFrame(() => (div.querySelector("i").style.width = `${r[metric] * 100}%`)));
      return div;
    }));
  };
  $$("#f-set, #f-metric").forEach((s) => s.addEventListener("change", draw));
  draw();
}

// Falling transactions on the sign-in screen
const stream = $(".stream");
if (stream) for (let i = 0; i < 16; i++) {
  const lane = document.createElement("span"), drop = document.createElement("b");
  drop.style.setProperty("--d", `${3 + (i * 7) % 5}s`);
  drop.style.setProperty("--delay", `${-(i * 1.3) % 6}s`);
  if (i % 7 === 3) drop.className = "hot";
  lane.append(drop); stream.append(lane);
}

// Fill a form with an example
$$("[data-fill]").forEach((b) => b.addEventListener("click", () => {
  Object.entries(JSON.parse(b.dataset.fill)).forEach(([k, v]) => {
    const field = $(`[name="${k}"]`);
    field.value = v;
    field.classList.remove("filled"); void field.offsetWidth; field.classList.add("filled");
  });
}));
