// MadPhy desktop app page. Every number shown comes from the Python solver via /api;
// nothing is computed here except layout. AI text is shown only in the labelled AI box.

const TOKEN = new URLSearchParams(location.search).get("t") || "";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const human = (k) => k.replace(/_/g, " ");

async function api(method, ...args) {
  const r = await fetch(`/api/${method}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-MadPhy-Token": TOKEN },
    body: JSON.stringify({ args }),
  });
  if (!r.ok) throw new Error(`${method}: HTTP ${r.status}`);
  const body = await r.json();
  if (!body.ok) throw new Error(body.error);
  return body.result;
}

// ---- log & errors --------------------------------------------------------------------------

const errors = [];
function log(line, cls = "") {
  const el = $("log");
  const span = document.createElement("span");
  if (cls) span.className = cls;
  span.textContent = `${new Date().toLocaleTimeString()}  ${line}\n`;
  el.appendChild(span);
  el.scrollTop = el.scrollHeight;
}
function fail(err) {
  const msg = err instanceof Error ? err.message : String(err);
  log(`ERROR: ${msg}`, "err");
  errors.unshift({ t: new Date().toLocaleTimeString(), msg });
  $("ck-errors").innerHTML = errors.map((e) => `<li class="error"><b>${e.t}</b> ${esc(e.msg)}</li>`).join("");
  $("badge-errors").textContent = String(errors.length + failedChecks);
}
async function guard(fn) {
  try { return await fn(); } catch (e) { fail(e); }
}

// ---- tabs ----------------------------------------------------------------------------------

let activeTab = "overview";
const onTab = {};
document.querySelectorAll(".tabs button").forEach((b) =>
  b.addEventListener("click", () => showTab(b.dataset.tab)));
function showTab(name) {
  activeTab = name;
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === name));
  document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("on", p.id === `tab-${name}`));
  onTab[name]?.();
}

// ---- state ---------------------------------------------------------------------------------

let S = {};          // AppApi.state()
let summary = null;  // AppApi.summary()
let calc = null;     // AppApi.calculations()
let opened = null;   // AppApi.open_spec()
let failedChecks = 0;

async function refresh() {
  S = await api("state");
  const busy = S.busy;
  $("btn-design").disabled = busy || !S.spec_path;
  $("btn-build").disabled = busy || !S.designed || !S.can_build || (S.passed === false && !$("cb-failed").checked);
  $("btn-cfd").disabled = busy || !S.designed || !S.can_cfd;
  $("btn-stop").disabled = !busy;
  $("btn-folder").disabled = !S.output;
  $("btn-pick").disabled = busy || !S.can_pick;
  $("ai-suggest").disabled = $("ai-answer").disabled = busy || !S.designed;
  $("ai-cfd").disabled = busy || !S.cfd_case;
  $("pb-solve").disabled = busy;
  $("btn-save").disabled = $("btn-validate").disabled = !S.spec_path;
  const ck = $("chip-checks");
  ck.className = "chip" + (S.passed === true ? " good" : S.passed === false ? " bad" : "");
  ck.textContent = S.passed === true ? "✓ checks passed" : S.passed === false ? "✕ checks failed" : "checks: —";
  $("chip-tier").textContent = `tier: ${S.tier ?? "—"}`;
}

// ---- jobs ----------------------------------------------------------------------------------

async function runJob(start, label, onDone) {
  let job;
  try { job = await start(); } catch (e) { fail(e); return; }
  const chip = $("chip-job");
  chip.className = "chip busy"; chip.textContent = label;
  log(`${label}…`);
  await refresh();
  let next = 0;
  for (;;) {
    await new Promise((r) => setTimeout(r, 400));
    let st;
    try { st = await api("poll", job.id, next); } catch (e) { fail(e); break; }
    st.log.forEach((l) => log(l));
    next = st.next;
    if (st.done) {
      if (st.error) fail(`${label}: ${st.error}`);
      else { log(`${label}: done`, "ok"); await guard(() => onDone(st.result)); }
      break;
    }
  }
  chip.className = "chip"; chip.textContent = "idle";
  await refresh();
}

// ---- open / spec ---------------------------------------------------------------------------

async function openSpec(o) {
  if (!o) return;
  opened = o; summary = calc = null; viewerData = null;
  $("specname").textContent = `${o.domain} · ${o.name} — ${o.path}`;
  $("editor").value = o.text;
  $("edit-result").innerHTML = "";
  renderSpec(); renderOverview(); renderChecks(); renderCalcList();
  $("cfd-body").hidden = true; $("cfd-empty").hidden = false;
  log(`opened ${o.path}`);
  await refresh();
}

function flatten(obj, prefix = "", out = []) {
  for (const [k, v] of Object.entries(obj)) {
    const key = prefix ? `${prefix}.${k}` : k;
    if (v && typeof v === "object" && !Array.isArray(v)) flatten(v, key, out);
    else out.push([key, v]);
  }
  return out;
}
function renderSpec() {
  const o = opened;
  $("spec-empty").hidden = !!o; $("spec-body").hidden = !o;
  if (!o) return;
  $("spec-meta").textContent = `${o.path}  ·  domain ${o.domain}`;
  $("spec-defaults").innerHTML = o.defaults_used.length
    ? o.defaults_used.map((d) => `<span class="pill">${esc(d)}</span>`).join("")
    : `<span class="muted">none: every field was given</span>`;
  const defaults = new Set(o.defaults_used);
  $("spec-table").innerHTML = `<tr><th>Field</th><th>Value</th><th></th></tr>` +
    flatten(o.resolved).map(([k, v]) =>
      `<tr><td class="mono">${esc(k)}</td><td class="mono">${esc(JSON.stringify(v))}</td><td class="muted">${defaults.has(k) ? "default" : ""}</td></tr>`).join("");
}

// ---- overview ------------------------------------------------------------------------------

function renderOverview() {
  const s = summary;
  $("ov-empty").hidden = !!s; $("ov-body").hidden = !s;
  if (!s) return;
  $("ov-tiles").innerHTML = s.headline.map((h) => {
    const num = h.n === 1 ? h.text.slice(0, h.text.length - (h.unit ? h.unit.length : 0)).trim() : h.text;
    return `<div class="tile" data-key="${esc(h.key)}" title="show the calculation"><div class="k">${esc(human(h.key))}</div>` +
      `<div class="v">${esc(num)}<span class="u">${esc(h.n === 1 ? h.unit : "")}</span></div></div>`;
  }).join("");
  $("ov-tiles").querySelectorAll(".tile").forEach((t) => t.addEventListener("click", () => jumpTo(t.dataset.key)));
  $("ov-meta").textContent = `run ${s.run_dir}  ·  tier ${s.tier}  ·  checks ${s.passed ? "PASSED" : "FAILED"}`;
  renderCard();
}
function renderCard() {
  const f = $("ov-filter").value.toLowerCase();
  $("ov-card").innerHTML = `<tr><th>Quantity</th><th>Value</th></tr>` + summary.card
    .filter((c) => !f || c.key.includes(f))
    .map((c) => `<tr class="click" data-key="${esc(c.key)}"><td>${esc(human(c.key))}</td><td class="num">${esc(c.text)}</td></tr>`).join("");
  $("ov-card").querySelectorAll("tr.click").forEach((r) => r.addEventListener("click", () => jumpTo(r.dataset.key)));
}
$("ov-filter").addEventListener("input", renderCard);

// ---- checks --------------------------------------------------------------------------------

const STATUS = { pass: "✓ pass", fail: "✕ FAIL", error: "✕ ERROR", warn: "! warn", not_applicable: "– n/a" };
function renderChecks() {
  const s = summary;
  $("ck-empty").hidden = !!s; $("ck-body").hidden = !s;
  failedChecks = s ? s.checks.filter((c) => c.status === "fail" || c.status === "error").length : 0;
  $("badge-errors").textContent = failedChecks + errors.length ? String(failedChecks + errors.length) : "";
  if (!s) return;
  const n = (st) => s.checks.filter((c) => c.status === st).length;
  $("ck-tiles").innerHTML = [["passed", n("pass")], ["failed", n("fail") + n("error")], ["warnings", n("warn")], ["not applicable", n("not_applicable")]]
    .map(([k, v]) => `<div class="tile"><div class="k">${k}</div><div class="v">${v}</div></div>`).join("");
  const q = (m) => typeof m === "number" ? m.toPrecision(5)
    : m && typeof m === "object" && "value" in m ? `${Array.isArray(m.value) ? "[…]" : Number(m.value).toPrecision(5)} ${m.unit === "dimensionless" ? "" : m.unit}` : (m ?? "");
  $("ck-table").innerHTML = `<tr><th>Status</th><th>Check</th><th>Measured</th><th>Limit</th><th>Margin</th><th>Message</th></tr>` +
    s.checks.map((c) => `<tr><td class="st ${c.status}">${STATUS[c.status] ?? c.status}</td>` +
      `<td><b>${esc(c.check_id)}</b><div class="muted">${esc(c.description)}</div>` +
      (c.citations.length ? `<div class="muted" style="font-size:11px">${esc(c.citations.join("; "))}</div>` : "") + `</td>` +
      `<td class="num">${esc(q(c.measured))}</td><td class="num">${esc(c.limit ?? "")}</td><td class="num">${esc(q(c.margin))}</td>` +
      `<td>${esc(c.message)}${c.detail ? `<div class="muted">${esc(c.detail)}</div>` : ""}</td></tr>`).join("");
  $("ck-flags").innerHTML = s.flags.length
    ? s.flags.map((f) => `<li class="${f.severity}"><b>${esc(f.severity)}</b> ${esc(f.code)}: ${esc(f.message)}</li>`).join("")
    : `<li class="muted">none</li>`;
  $("ck-assumptions").innerHTML = s.assumptions.map((a) => `<li>${esc(a)}</li>`).join("");
}

// ---- calculations --------------------------------------------------------------------------

let calcSel = null;
const byId = () => Object.fromEntries((calc?.nodes ?? []).map((n, i) => [n.id, { ...n, step: i + 1 }]));
let nodeIndex = {};

function calcMatches(n) {
  const kind = $("calc-kind").value;
  if (kind === "equation" && n.kind !== "equation") return false;
  if (kind === "library" && n.kind !== "library") return false;
  if (kind === "input" && !["spec_input", "default"].includes(n.kind)) return false;
  if (kind === "card" && !n.on_card) return false;
  const f = $("calc-filter").value.toLowerCase();
  return !f || `${n.label} ${n.source} ${n.formula}`.toLowerCase().includes(f);
}
function renderCalcList() {
  const list = $("calc-items");
  if (!calc) { list.innerHTML = ""; $("calc-count").textContent = ""; $("calc-detail").innerHTML = `<div class="empty">Press <b>Design</b>, then pick a step to see the numbers behind it.</div>`; return; }
  const shown = calc.nodes.map((n, i) => [n, i + 1]).filter(([n]) => calcMatches(n));
  const counts = calc.nodes.reduce((a, n) => ((a[n.kind] = (a[n.kind] || 0) + 1), a), {});
  $("calc-count").textContent = `${calc.nodes.length} values computed in this order: ` +
    Object.entries(counts).map(([k, v]) => `${v} ${k.replace("_", " ")}`).join(", ") + ` · showing ${shown.length}`;
  list.innerHTML = shown.map(([n, i]) =>
    `<li data-id="${n.id}" class="${n.id === calcSel ? "on" : ""}"><span class="n">${i}</span>` +
    `<span class="l"><span class="kind ${n.kind}">${esc(n.kind.replace("_", " "))}</span>${esc(n.label)}</span>` +
    `<span class="val">${esc(n.value.text)}</span></li>`).join("");
  list.querySelectorAll("li").forEach((li) => li.addEventListener("click", () => selectNode(li.dataset.id)));
}
$("calc-filter").addEventListener("input", renderCalcList);
$("calc-kind").addEventListener("change", renderCalcList);

function selectNode(id, banner = "") {
  const n = nodeIndex[id];
  if (!n) return;
  calcSel = id;
  document.querySelectorAll("#calc-items li").forEach((li) => {
    li.classList.toggle("on", li.dataset.id === id);
    if (li.dataset.id === id) li.scrollIntoView({ block: "nearest" });
  });
  const ins = n.inputs.map((i) => ({ ...i, node: nodeIndex[i.id] }));
  const sym = n.kind === "equation" ? "=" : "←";
  const subst = ins.length
    ? ins.map((i) => `<div>${esc(i.name)} = <a data-id="${i.id}">${esc(i.node?.value.text ?? i.id)}</a> <span class="muted">(step ${i.node?.step ?? "?"})</span></div>`).join("") +
      `<div><span class="arrow">⇒</span> <b>${esc(n.label)} ${sym} ${esc(n.value.text)}</b></div>`
    : `<div><b>${esc(n.label)} ${sym} ${esc(n.value.text)}</b></div>`;
  const what = {
    equation: "computed by a cited equation",
    library: `computed by a library: ${n.library ?? ""}`,
    spec_input: "given in the spec",
    default: "schema default (not given in the spec)",
    setting: "numerical setting",
    constant: "physical constant",
  }[n.kind] ?? n.kind;
  const facts = [
    ["Step", `${n.step} of ${calc.nodes.length}`],
    ["Source", `${n.source}${n.function ? ` · ${n.function}` : ""}`],
    ["Origin", what],
    n.fidelity && ["Fidelity", n.fidelity],
    n.citations.length && ["Citations", n.citations.join("<br>")],
    Object.keys(n.options).length && ["Options", esc(JSON.stringify(n.options))],
    n.assumptions.length && ["Assumptions", n.assumptions.map(esc).join("<br>")],
    ["Uncertainty", esc(n.uncertainty)],
    n.note && ["Note", esc(n.note)],
    n.flags.length && ["Flags", n.flags.map(esc).join("<br>")],
  ].filter(Boolean);
  const used = calc.nodes.filter((m) => m.inputs.some((i) => i.id === id));
  $("calc-detail").innerHTML =
    (banner ? `<div class="replay-banner">${banner}</div>` : "") +
    `<h2 class="title">${esc(human(n.label))}</h2><div class="muted">${n.on_card ? "on the design card" : "intermediate value"}</div>` +
    `<div class="bigval">${esc(n.value.text)}</div>` +
    (n.formula ? `<div class="formula">${esc(n.formula)}</div>` : n.kind === "equation" ? `<div class="formula muted">(no formula text in the model; see the citation)</div>` : "") +
    (n.value.n > 1 ? `<div class="chart" id="calc-chart"></div>` : "") +
    `<div class="subst">${subst}</div>` +
    `<dl class="facts">${facts.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>` +
    (used.length ? `<h3>Used by</h3><div class="subst">${used.map((m) => `<a data-id="${m.id}">${esc(m.label)}</a>`).join(", ")}</div>` : "");
  $("calc-detail").querySelectorAll("a[data-id]").forEach((a) => a.addEventListener("click", () => selectNode(a.dataset.id)));
  if (n.value.n > 1) lineChart($("calc-chart"), n.value, n.label);
}

function jumpTo(cardKey) {
  if (!calc) return;
  const n = calc.nodes.find((m) => m.label === cardKey && m.on_card);
  showTab("calc");
  if (n) { $("calc-kind").value = "all"; $("calc-filter").value = ""; renderCalcList(); selectNode(n.id); }
}

let replayTimer = null;
$("btn-replay").addEventListener("click", () => {
  if (replayTimer) { clearInterval(replayTimer); replayTimer = null; $("btn-replay").textContent = "▶ Replay"; return; }
  if (!calc) return;
  $("calc-kind").value = "all"; $("calc-filter").value = ""; renderCalcList();
  let i = 0;
  $("btn-replay").textContent = "■ Stop replay";
  replayTimer = setInterval(() => {
    if (i >= calc.nodes.length) { clearInterval(replayTimer); replayTimer = null; $("btn-replay").textContent = "▶ Replay"; return; }
    const n = calc.nodes[i++];
    selectNode(n.id, `replaying the solver: step ${i} / ${calc.nodes.length}`);
  }, 450);
});

// Single-series line chart (dataviz: 2px line, recessive axes, crosshair + tooltip, no legend).
function lineChart(host, v, label) {
  const W = host.clientWidth || 600, H = 220, m = { l: 64, r: 16, t: 14, b: 34 };
  const ys = v.values, xs = v.x ?? v.index;
  const xl = v.x ? v.x_label : "point index";
  const [x0, x1] = [Math.min(...xs), Math.max(...xs)], [y0, y1] = [Math.min(...ys), Math.max(...ys)];
  const pad = (y1 - y0) * 0.06 || Math.abs(y0) * 0.05 || 1;
  const sx = (x) => m.l + ((x - x0) / (x1 - x0 || 1)) * (W - m.l - m.r);
  const sy = (y) => H - m.b - ((y - (y0 - pad)) / (y1 - y0 + 2 * pad)) * (H - m.t - m.b);
  const ticks = (a, b, n) => Array.from({ length: n + 1 }, (_, i) => a + ((b - a) * i) / n);
  const fmt = (x) => Number(x).toPrecision(4).replace(/\.?0+(e|$)/, "$1");
  const d = ys.map((y, i) => `${i ? "L" : "M"}${sx(xs[i]).toFixed(1)},${sy(y).toFixed(1)}`).join("");
  host.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)} against ${esc(xl)}">` +
    ticks(y0 - pad, y1 + pad, 4).map((t) => `<line x1="${m.l}" x2="${W - m.r}" y1="${sy(t)}" y2="${sy(t)}" stroke="#2a2a2a"/>` +
      `<text x="${m.l - 6}" y="${sy(t) + 4}" fill="#9c9c9c" font-size="10" text-anchor="end">${fmt(t)}</text>`).join("") +
    ticks(x0, x1, 5).map((t) => `<text x="${sx(t)}" y="${H - m.b + 14}" fill="#9c9c9c" font-size="10" text-anchor="middle">${fmt(t)}</text>`).join("") +
    `<text x="${(W + m.l) / 2}" y="${H - 4}" fill="#9c9c9c" font-size="10" text-anchor="middle">${esc(xl)}</text>` +
    `<text x="12" y="${m.t + 2}" fill="#9c9c9c" font-size="10">${esc(v.unit)}</text>` +
    `<path d="${d}" fill="none" stroke="#338ced" stroke-width="2" stroke-linejoin="round"/>` +
    `<line id="xh" y1="${m.t}" y2="${H - m.b}" stroke="#9c9c9c" stroke-dasharray="3 3" visibility="hidden"/>` +
    `<circle id="xp" r="4" fill="#338ced" stroke="#191919" stroke-width="2" visibility="hidden"/>` +
    `<rect x="${m.l}" y="${m.t}" width="${W - m.l - m.r}" height="${H - m.t - m.b}" fill="transparent"/></svg><div class="tip" hidden></div>`;
  const svg = host.querySelector("svg"), tip = host.querySelector(".tip");
  svg.addEventListener("mousemove", (e) => {
    const r = svg.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * W;
    let best = 0;
    xs.forEach((x, i) => { if (Math.abs(sx(x) - px) < Math.abs(sx(xs[best]) - px)) best = i; });
    const cx = sx(xs[best]), cy = sy(ys[best]);
    svg.querySelector("#xh").setAttribute("x1", cx); svg.querySelector("#xh").setAttribute("x2", cx);
    svg.querySelector("#xh").setAttribute("visibility", "visible");
    const p = svg.querySelector("#xp"); p.setAttribute("cx", cx); p.setAttribute("cy", cy); p.setAttribute("visibility", "visible");
    tip.hidden = false;
    tip.textContent = `${xl.split(" ")[0]} ${fmt(xs[best])} → ${fmt(ys[best])} ${v.unit}`;
    tip.style.left = `${(cx / W) * r.width + 10}px`; tip.style.top = `${(cy / H) * r.height - 28}px`;
  });
  svg.addEventListener("mouseleave", () => { tip.hidden = true; svg.querySelector("#xh").setAttribute("visibility", "hidden"); svg.querySelector("#xp").setAttribute("visibility", "hidden"); });
}

// ---- design results ------------------------------------------------------------------------

async function loadDesign(sum) {
  summary = sum;
  calc = await api("calculations");
  nodeIndex = byId();
  calcSel = null;
  viewerData = null;
  renderOverview(); renderChecks(); renderCalcList();
  const first = calc.nodes.find((n) => n.on_card && n.kind === "equation" && n.formula);
  if (first) selectNode(first.id);
  log(`design ${sum.passed ? "passed" : "FAILED"} its checks; ${calc.nodes.length} computed values`, sum.passed ? "ok" : "err");
  if (activeTab === "view3d") onTab.view3d();
}

// ---- 3D viewer (lazy) ----------------------------------------------------------------------

let viewer = null, viewerData = null;
onTab.view3d = async () => {
  if (!S.designed || !S.can_build) { $("v-empty").hidden = false; return; }
  await guard(async () => {
    if (!viewerData) {
      viewerData = await api("preview");
      const sel = $("v-color");
      sel.innerHTML = `<option value="">material</option>` +
        Object.keys(viewerData.overlays).map((k) => `<option value="${esc(k)}">${esc(human(k))}</option>`).join("");
    }
    $("v-empty").hidden = true;
    $("v-label").textContent = viewerData.label;
    if (!viewer) viewer = await import("./viewer.js").then((m) => m.createViewer($("viewer")));
    viewer.show(viewerData, viewerOptions());
  });
};
const viewerOptions = () => ({
  mode: $("v-mode").value, color: $("v-color").value,
  channels: $("v-channels").checked, holes: $("v-holes").checked, rings: $("v-rings").checked,
});
["v-mode", "v-color", "v-channels", "v-holes", "v-rings"].forEach((id) =>
  $(id).addEventListener("change", () => viewer && viewerData && viewer.show(viewerData, viewerOptions())));
$("v-reset").addEventListener("click", () => viewer?.reset());

// ---- CFD -----------------------------------------------------------------------------------

function renderCfd(r) {
  $("cfd-empty").hidden = true; $("cfd-body").hidden = false;
  $("cfd-meta").textContent = `case ${r.case_dir}` + (r.tolerance_pct != null ? `  ·  tolerance ${r.tolerance_pct} %: ${r.passed ? "within" : "OUTSIDE"}` : "");
  $("cfd-table").innerHTML = `<tr><th>Quantity</th><th>CFD (SU2)</th><th>Predicted (1D)</th><th>Unit</th><th>Error</th></tr>` +
    r.rows.map((x) => `<tr><td>${esc(human(x.key))}</td><td class="num">${Number(x.cfd).toPrecision(5)}</td><td class="num">${Number(x.predicted).toPrecision(5)}</td>` +
      `<td>${esc(x.unit)}</td><td class="num">${x.error_pct == null ? "—" : `${x.error_pct >= 0 ? "+" : ""}${x.error_pct.toFixed(2)} %`}</td></tr>`).join("");
  showTab("cfd");
}

// ---- AI (ADR-0005) -------------------------------------------------------------------------

function showAi(r) {
  $("ai-box").hidden = false;
  $("ai-title").textContent = r.label;
  $("ai-text").textContent = r.text;
  log("AI answer shown in the AI tab (labelled, not saved)", "ai");
  showTab("ai");
}
function showSuggestion(r) {
  const box = $("ai-suggestion");
  box.hidden = false;
  box.innerHTML = `<h3>AI proposal (not applied)</h3><table class="grid"><tr><th>Spec field</th><th>Now</th><th>Proposed</th></tr>` +
    r.changes.map((c) => `<tr><td class="mono">${esc(c.path)}</td><td class="num">${esc(c.old)}</td><td class="num">${esc(c.new)}</td></tr>`).join("") +
    `</table><p><b>Why:</b> ${esc(r.reason)}</p><div class="row"><button class="primary" id="ai-apply">Apply change and redesign</button><button id="ai-skip">Skip, keep design</button></div>`;
  $("ai-apply").addEventListener("click", async () => {
    box.hidden = true;
    const out = await guard(() => api("ai_apply"));
    if (!out) return;
    await openSpec(out.opened);
    await followJob(out.job, "design", designDone);
  });
  $("ai-skip").addEventListener("click", async () => { box.hidden = true; await guard(() => api("ai_skip")); log("AI suggestion skipped; design unchanged"); });
  showTab("ai");
}
// ---- problem statement -> AI draft -> solver rounds (ADR-0006 step 1) ----------------------

function showSolution(r) {
  const choices = r.choices.map((c) =>
    `<tr><td class="mono">${esc(c.path)}</td><td class="mono">${esc(c.value_json)}</td>` +
    `<td>${c.from_statement ? "from your statement" : "<b>chosen by AI</b>"}</td><td>${esc(c.reason)}</td></tr>`).join("");
  const questions = r.open_questions.length
    ? `<ul>${r.open_questions.map((q) => `<li>${esc(q)}</li>`).join("")}</ul>` : "";
  const rounds = r.rounds.map((c) => {
    const status = c.error ? `✕ solver stopped` : c.passed ? "✓ all checks passed" : `✕ ${c.counts.fail} check(s) failed`;
    const changes = c.changes.length
      ? `<div class="ai-box"><div class="ai-title">AI's change for this round (an input, not a result)</div>` +
        `<table class="grid">${c.changes.map((x) => `<tr><td class="mono">${esc(x.path)}</td><td class="mono">${esc(x.new)}</td></tr>`).join("")}</table>` +
        `<p style="padding:0 12px">${esc(c.reason)}</p></div>` : "";
    const failed = c.failed.length
      ? `<ul class="fail-list">${c.failed.map((f) => `<li><b>${esc(f.check_id)}</b>: ${esc(f.message)}</li>`).join("")}</ul>` : "";
    const head = c.headline.map((h) =>
      `<div class="tile"><div class="k">${esc(human(h.key))}</div><div class="v" style="font-size:15px">${esc(h.text)}</div></div>`).join("");
    return `<div class="card round ${c.passed ? "pass" : ""}"><h3>Round ${c.round} <span class="st ${c.passed ? "pass" : "fail"}">${status}</span>` +
      `<span class="src">checks and values from the solver</span></h3>` + changes +
      (c.error ? `<p class="err">${esc(c.error)}</p>` : "") + failed +
      (head ? `<div class="tiles">${head}</div>` : "") +
      `<div class="row" style="margin-top:10px"><button class="primary" data-accept="${c.round}">Accept round ${c.round}</button>` +
      `<span class="hint">saves this spec to runs/ai_specs/ and opens it; then press Design</span></div></div>`;
  }).join("");
  $("pb-out").innerHTML =
    `<div class="ai-box"><div class="ai-title">AI's inputs for the first draft (not from the solver, not verified)</div>` +
    `<table class="grid"><tr><th>Spec field</th><th>Value</th><th>Source</th><th>Reason</th></tr>${choices}</table>` +
    (questions ? `<h3 style="padding:0 12px">What your statement leaves open</h3>${questions}` : "") + `</div>` +
    (rounds || `<p class="hint">No round finished.</p>`);
  $("pb-out").querySelectorAll("[data-accept]").forEach((b) => b.addEventListener("click", async () => {
    const o = await guard(() => api("problem_accept", Number(b.dataset.accept)));
    if (!o) return;
    await openSpec(o);
    log(`accepted round ${b.dataset.accept}: ${o.path} (press Design for the real run)`, "ok");
    showTab("spec");
  }));
  showTab("problem");
}

async function followJob(job, label, onDone) { return runJob(async () => job, label, onDone); }

// ---- buttons -------------------------------------------------------------------------------

const designDone = (r) => loadDesign(r);
$("btn-design").addEventListener("click", () => runJob(() => api("design"), "design", designDone));
$("btn-build").addEventListener("click", () => runJob(
  () => api("build", $("sel-kernel").value, Number($("in-voxel").value), $("cb-failed").checked), "build geometry",
  (r) => log(`geometry written to ${r.output}${r.ok ? "" : " (see log: not OK)"}`, r.ok ? "ok" : "err")));
$("btn-cfd").addEventListener("click", () => runJob(
  () => api("run_cfd", $("sel-level").value, Number($("in-iter").value), $("in-su2").value), `CFD (${$("sel-level").value})`, renderCfd));
$("btn-stop").addEventListener("click", () => guard(async () => { await api("stop"); log("stop requested"); }));
$("btn-folder").addEventListener("click", () => guard(() => api("open_folder")));
$("cb-failed").addEventListener("change", refresh);
$("btn-pick").addEventListener("click", () => guard(async () => openSpec(await api("pick_spec"))));
$("btn-open").addEventListener("click", () => guard(async () => openSpec(await api("open_spec", $("in-path").value.trim()))));
$("sel-example").addEventListener("change", (e) => e.target.value && guard(async () => openSpec(await api("open_spec", e.target.value))));
$("pb-solve").addEventListener("click", () => runJob(
  () => api("problem_solve", $("pb-statement").value, Number($("pb-rounds").value)), "problem", showSolution));
$("ai-suggest").addEventListener("click", () => runJob(() => api("ai_suggest"), "AI suggestion", showSuggestion));
$("ai-answer").addEventListener("click", () => runJob(() => api("ai_answer"), "AI's answer", showAi));
$("ai-cfd").addEventListener("click", () => runJob(() => api("ai_explain_cfd"), "AI on CFD", showAi));
$("btn-clear").addEventListener("click", () => { $("log").innerHTML = ""; });

$("btn-validate").addEventListener("click", () => guard(async () => {
  const r = await api("validate_spec", $("editor").value);
  $("edit-result").innerHTML = r.ok ? `<p class="ok">✓ Valid spec. Save it as a new version, then Design.</p>`
    : `<p class="err">✕ Not valid:\n${esc(r.errors.join("\n"))}</p>`;
}));
$("btn-save").addEventListener("click", async () => {
  try {
    const o = await api("save_spec_version", $("editor").value);
    await openSpec(o);
    $("edit-result").innerHTML = `<p class="ok">✓ Saved and opened ${esc(o.path)}. Press Design.</p>`;
  } catch (e) {
    $("edit-result").innerHTML = `<p class="err">✕ Not saved:\n${esc(e.message)}</p>`;
    fail(e);
  }
});
$("btn-revert").addEventListener("click", () => { if (opened) $("editor").value = opened.text; $("edit-result").innerHTML = ""; });
$("editor").addEventListener("keydown", (e) => {
  if (e.key === "Tab") { e.preventDefault(); const t = e.target, p = t.selectionStart; t.setRangeText("  ", p, t.selectionEnd, "end"); }
});

// ---- start ---------------------------------------------------------------------------------

(async () => {
  await guard(async () => {
    await refresh();
    $("sel-level").innerHTML = S.mesh_levels.map((l) => `<option>${esc(l)}</option>`).join("");
    $("in-su2").value = S.su2_path || "";
    $("row-path").hidden = S.can_pick;
    const ex = await api("examples");
    $("sel-example").innerHTML += ex.map((e) => `<option value="${esc(e.path)}">${esc(e.name)}</option>`).join("");
    const cur = await api("current");
    if (cur.spec) await openSpec(cur.spec);
    if (cur.summary) await loadDesign(cur.summary);
    // Deep links: #<tab> or #calc:<card key>.
    const [tab, key] = location.hash.slice(1).split(":");
    if (key) jumpTo(key); else if (tab) showTab(tab);
    log("MadPhy ready. Open a spec, then Design.");
  });
})();
