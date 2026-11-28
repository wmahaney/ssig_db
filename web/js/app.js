import { loadIndex, loadGraph, graphUrl, DIMENSION_NAMES } from "./data.js";
import { buildPredicate, sortEntries, stateToQuery, queryToState, toCSV, SET_MODES } from "./filters.js";
import { drawGraph, drawSpectrum, lineChart } from "./graphview.js";
import { ballGrowth, walkSimulation, mixingTime, cheegerLowerBound } from "./expansion.js";

const params = new URLSearchParams(location.search);
// Real data lives at <repo>/data/index.json; until it exists, fall back to the
// bundled sample so the page is usable. ?index=<url> overrides both.
const CANDIDATE_INDEXES = params.get("index") ? [params.get("index")] : ["../data/index.json", "sample/index.json"];
let INDEX_URL;
const PAGE_SIZE = 50;
const PRIMARY_NUMERIC = ["p", "N"];
const DEFAULT_COLUMNS = ["dimension", "p", "L", "N", "level_structure", "polarization", "num_vertices",
                         "degree", "lambda2", "spectral_gap", "is_ramanujan", "diameter"];
const COLS_KEY = "ssig.columns";

const $ = (s) => document.querySelector(s);
const h = (tag, props = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null && v !== false) n.setAttribute(k, v === true ? "" : v);
  }
  n.append(...kids.flat().filter((x) => x != null));
  return n;
};

let db, state, page = 0, visibleCols, selectedId = null;

function fmtValue(f, v) {
  if (v == null) return h("span", { class: "muted" }, "—");
  if (f.type === "bool") return h("span", { class: v ? "yes" : "no" }, v ? "yes" : "no");
  if (f.type === "float") return String(+v.toFixed(4));
  if (Array.isArray(v)) return `{${v.join(", ")}}`;
  if (f.key === "level_structure") return formatLevel(v);
  return String(v);
}
function formatLevel(v) {
  return { none: "none", Gamma0: "Γ₀", Gamma1: "Γ₁", Gamma: "Γ (full)", full: "Γ (full)" }[v] ?? v;
}

function loadColumns() {
  try {
    const saved = JSON.parse(localStorage.getItem(COLS_KEY) ?? "null");
    if (Array.isArray(saved)) return new Set(saved.filter((k) => db.fields.some((f) => f.key === k)));
  } catch {}
  return new Set(DEFAULT_COLUMNS.filter((k) => db.fields.some((f) => f.key === k)));
}
function saveColumns() { try { localStorage.setItem(COLS_KEY, JSON.stringify([...visibleCols])); } catch {} }

// ---------- filter panel ----------
function buildFilters() {
  const fields = db.fields;
  const byKey = Object.fromEntries(fields.map((f) => [f.key, f]));
  const panel = $("#filters");
  panel.replaceChildren();

  // Dimension chips: always list 1..4 so the roadmap is visible, with counts.
  const dimCounts = countBy("dimension");
  const dims = [...new Set([1, 2, 3, 4, ...Object.keys(dimCounts).map(Number)])].sort((a, b) => a - b);
  panel.append(chipGroup("dimension", "Dimension", dims.map((d) => ({
    value: d, label: DIMENSION_NAMES[d] ?? `g = ${d}`, count: dimCounts[d] ?? 0,
  }))));

  if (byKey.p) panel.append(numericInput(byKey.p, hintFor("p")));
  if (byKey.L?.type === "set") panel.append(setInput(byKey.L));
  if (byKey.N) panel.append(numericInput(byKey.N, hintFor("N")));

  if (byKey.level_structure) {
    const c = countBy("level_structure");
    panel.append(chipGroup("level_structure", "Level structure",
      Object.keys(c).sort().map((v) => ({ value: v, label: formatLevel(v), count: c[v] }))));
  }
  for (const key of ["polarization", "mu"]) {
    if (!byKey[key] || byKey[key].type !== "category") continue;
    const c = countBy(key);
    const opts = Object.keys(c).filter((v) => v !== "null" && v !== "undefined").sort();
    if (!opts.length) continue;
    panel.append(chipGroup(key, byKey[key].label, opts.map((v) => ({ value: v, label: v, count: c[v] }))));
  }
  for (const f of fields.filter((f) => f.type === "bool")) panel.append(boolSelect(f));

  const more = h("details", { class: "more", open: fields.some((f) => (isMoreNumeric(f) && state.numeric[f.key]) ||
      (f.type === "set" && f.key !== "L" && state.setFilters[f.key]?.text)) || undefined },
    h("summary", {}, "More filters"),
    fields.filter(isMoreNumeric).map((f) => numericInput(f, rangeHint(f))));
  panel.append(more);

  for (const f of fields.filter((f) => f.type === "set" && f.key !== "L")) more.append(setInput(f));
  const cats = fields.filter((f) => f.type === "category" && !["level_structure", "polarization", "mu"].includes(f.key));
  for (const f of cats) {
    const c = countBy(f.key);
    more.append(chipGroup(f.key, f.label, Object.keys(c).sort().map((v) => ({ value: v, label: v, count: c[v] }))));
  }
}
const isMoreNumeric = (f) => (f.type === "int" || f.type === "float") && !PRIMARY_NUMERIC.includes(f.key) && f.key !== "dimension";

function countBy(key) {
  const c = {};
  for (const e of db.entries) c[e[key]] = (c[e[key]] ?? 0) + 1;
  return c;
}
function hintFor(key) {
  const vals = [...new Set(db.entries.map((e) => e[key]).filter((v) => v != null))].sort((a, b) => a - b);
  if (!vals.length) return "no values yet";
  return vals.length <= 6 ? `values: ${vals.join(", ")}` : `${vals[0]} to ${vals.at(-1)}`;
}
function rangeHint(f) {
  const vals = db.entries.map((e) => e[f.key]).filter((v) => v != null);
  if (!vals.length) return "";
  const r = (x) => (f.type === "float" ? +x.toFixed(3) : x);
  return `${r(Math.min(...vals))} to ${r(Math.max(...vals))}`;
}

function numericInput(f, hint) {
  const id = `f-${f.key}`;
  const input = h("input", { id, type: "text", inputmode: "text", autocomplete: "off", spellcheck: "false",
    placeholder: f.key === "N" ? "e.g. 1, 2-11" : "e.g. 7, 5-100, >50",
    value: state.numeric[f.key] ?? "",
    oninput: (ev) => { state.numeric[f.key] = ev.target.value; update(); } });
  return h("div", { class: "field" },
    h("label", { for: id, title: f.title }, f.label, h("span", { class: "hint" }, hint)),
    input, h("div", { class: "err", id: `${id}-err`, "aria-live": "polite" }));
}

function setInput(f) {
  const id = `f-${f.key}`;
  const cur = state.setFilters[f.key] ?? (state.setFilters[f.key] = { text: "", mode: "exact" });
  const sets = [...new Set(db.entries.map((e) => (e[f.key] ?? []).join(",")).filter(Boolean))]
    .sort((a, b) => a.length - b.length || a.localeCompare(b, undefined, { numeric: true }));
  const hint = sets.length <= 5 ? sets.map((s) => `{${s}}`).join(" ") : `${sets.length} sets`;
  const labels = { exact: "exactly", contains: "contains", within: "within", any: "any of" };
  return h("div", { class: "field" },
    h("label", { for: id, title: f.title }, f.label, h("span", { class: "hint" }, hint)),
    h("div", { class: "set-row" },
      h("select", { "aria-label": `${f.label} match mode`, title: "exactly: L = S · contains: L ⊇ S · within: L ⊆ S · any of: L ∩ S ≠ ∅",
        onchange: (ev) => { cur.mode = ev.target.value; update(); } },
        SET_MODES.map((m) => h("option", { value: m, selected: cur.mode === m || undefined }, labels[m]))),
      h("input", { id, type: "text", autocomplete: "off", spellcheck: "false", placeholder: "e.g. 2,3",
        value: cur.text, oninput: (ev) => { cur.text = ev.target.value; update(); } })),
    h("div", { class: "err", id: `${id}-err`, "aria-live": "polite" }));
}

function chipGroup(key, label, options) {
  const sel = state.sets[key] ?? (state.sets[key] = new Set());
  return h("fieldset", { class: "chips" }, h("legend", {}, label),
    options.map((o) => {
      const btn = h("button", { type: "button", class: "chip", "aria-pressed": String(sel.has(o.value)),
        disabled: o.count === 0 || undefined,
        onclick: () => {
          sel.has(o.value) ? sel.delete(o.value) : sel.add(o.value);
          btn.setAttribute("aria-pressed", String(sel.has(o.value)));
          update();
        } }, o.label, h("span", { class: "count" }, String(o.count)));
      return btn;
    }));
}

function boolSelect(f) {
  const id = `f-${f.key}`;
  return h("div", { class: "field" }, h("label", { for: id, title: f.title }, f.label),
    h("select", { id, onchange: (ev) => { state.bools[f.key] = ev.target.value; update(); } },
      ["any", "yes", "no"].map((v) => h("option", { value: v, selected: (state.bools[f.key] ?? "any") === v || undefined }, v))));
}

// ---------- results ----------
function currentResults() {
  const pred = buildPredicate(state);
  for (const node of document.querySelectorAll(".err")) node.textContent = "";
  for (const [k, msg] of Object.entries(pred.errors)) { const n = $(`#f-${k}-err`); if (n) n.textContent = msg; }
  let rows = db.entries.filter(pred.test);
  if (state.sort) rows = sortEntries(rows, state.sort.key, state.sort.dir);
  else rows = sortEntries(rows, "dimension", 1);
  return rows;
}

function renderTable(rows) {
  const cols = db.fields.filter((f) => visibleCols.has(f.key));
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  page = Math.min(page, pages - 1);
  const slice = rows.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE);

  $("#count").textContent = `${rows.length.toLocaleString()} of ${db.entries.length.toLocaleString()} graphs`;
  const thead = h("tr", {}, cols.map((f) => {
    const active = state.sort?.key === f.key;
    return h("th", { scope: "col", title: f.title, "aria-sort": active ? (state.sort.dir > 0 ? "ascending" : "descending") : "none",
                     class: f.type === "int" || f.type === "float" ? "num" : "" },
      h("button", { type: "button", onclick: () => {
        state.sort = { key: f.key, dir: active ? -state.sort.dir : 1 };
        update();
      } }, f.label, h("span", { class: "arrow" }, active ? (state.sort.dir > 0 ? "▲" : "▼") : "")));
  }));
  const tbody = slice.map((e) => h("tr", {
      tabindex: "0", class: e.id === selectedId ? "selected" : "",
      onclick: () => openDetail(e), onkeydown: (ev) => { if (ev.key === "Enter") openDetail(e); } },
    cols.map((f) => h("td", { class: f.type === "int" || f.type === "float" ? "num" : "" }, fmtValue(f, e[f.key])))));
  $("#results thead").replaceChildren(thead);
  $("#results tbody").replaceChildren(...tbody);
  $("#empty").hidden = rows.length > 0;

  $("#pager").replaceChildren(
    h("button", { type: "button", disabled: page === 0 || undefined, onclick: () => { page--; update(false); } }, "← Prev"),
    h("span", {}, `Page ${page + 1} of ${pages}`),
    h("button", { type: "button", disabled: page >= pages - 1 || undefined, onclick: () => { page++; update(false); } }, "Next →"));
}

function renderColumnPicker() {
  $("#columns-list").replaceChildren(...db.fields.filter((f) => !f.hidden).map((f) =>
    h("label", { class: "col-opt" },
      h("input", { type: "checkbox", checked: visibleCols.has(f.key) || undefined,
        onchange: (ev) => { ev.target.checked ? visibleCols.add(f.key) : visibleCols.delete(f.key); saveColumns(); update(false); } }),
      f.label)));
}

let lastRows = [];
function update(resetPage = true) {
  if (resetPage) page = 0;
  lastRows = currentResults();
  renderTable(lastRows);
  $("#random").disabled = !lastRows.length;
  const qs = stateToQuery(state);
  const keep = params.get("index") ? `index=${encodeURIComponent(params.get("index"))}` : "";
  history.replaceState(null, "", "?" + [keep, qs].filter(Boolean).join("&") + location.hash);
}

// ---------- detail panel ----------
async function openDetail(e) {
  stopSim();
  selectedId = e.id;
  for (const tr of document.querySelectorAll("#results tbody tr")) tr.classList.remove("selected");
  const panel = $("#detail");
  panel.hidden = false;
  document.body.classList.add("has-detail");
  $("#detail-title").textContent = titleFor(e);
  const dl = h("dl", { class: "meta" }, db.fields.filter((f) => !f.hidden).flatMap((f) =>
    [h("dt", { title: f.title }, f.label), h("dd", {}, fmtValue(f, e[f.key]))]));
  const graphBox = h("div", { class: "viz" }, "Loading graph…");
  const specBox = h("div", { class: "viz" });
  const simBox = h("div", { class: "sim" });
  const inspector = h("div", { class: "inspector", hidden: true });
  const links = h("p", { class: "links" });
  $("#detail-body").replaceChildren(
    h("h3", {}, "Graph"), graphBox, links, inspector,
    h("h3", {}, "Local expansion"), simBox,
    h("h3", {}, "Spectrum"), specBox,
    h("h3", {}, "Metadata"), dl);
  location.hash = encodeURIComponent(e.id);
  try {
    const g = await loadGraph(INDEX_URL, e);
    if (selectedId !== e.id) return;
    if (!g) { graphBox.textContent = "No graph file for this entry."; return; }
    const hecke = e.hecke_bound ?? (e.dimension === 1 && e.L ? e.L.reduce((s, l) => s + 2 * Math.sqrt(l), 0) : null);
    drawSpectrum(specBox, g.spectrum, e.degree, hecke, e.ramanujan_bound);
    stopSim();
    let view = null;
    const inspect = (i) => { view?.select(i); if (i != null) showVertex(inspector, g, i, inspect); };
    view = drawGraph(graphBox, g, { onVertexClick: (i) => { inspect(i); sim?.setStart(i); } });
    sim = view && g.matrix ? setupSimulation(simBox, view, g, e) : null;
    if (!sim) simBox.textContent = "Needs the graph's adjacency to simulate.";
    if (g.fieldLabel) links.append(h("span", {}, g.fieldLabel), " · ");
    links.append(h("a", { href: graphUrl(INDEX_URL, e), download: `${e.id}.json` }, "Download graph JSON"));
  } catch (err) {
    graphBox.textContent = err.message;
  }
}
function titleFor(e) {
  const lvl = e.level_structure && e.level_structure !== "none" ? `, ${formatLevel(e.level_structure)}(${e.N ?? "?"})` : "";
  const L = e.L ? (e.L.length === 1 ? `ℓ = ${e.L[0]}` : `L = {${e.L.join(", ")}}`) : "";
  return `g = ${e.dimension}, p = ${e.p}, ${L}${lvl}`;
}
// ---------- vertex inspector ----------
function showVertex(box, g, i, go) {
  box.hidden = false;
  const label = (k) => g.vertexLabels?.[k] ?? String(k);
  const short = (k) => g.vertexShort?.[k] ?? label(k);
  const link = (k, suffix = "") => h("button", { type: "button", class: "vlink", title: label(k), onclick: () => go(k) }, short(k) + suffix);
  const val = (v) => (v && typeof v === "object" && v.matrix
    ? h("span", { class: "hmat" }, h("table", {}, v.matrix.map((row) => h("tr", {}, row.map((x) => h("td", {}, String(x)))))))
    : h("span", {}, String(v)));
  const rows = (g.vertexInfo?.[i] ?? []).flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, val(v))]);
  // out-neighbours with multiplicity, per degree when available
  const kinds = g.matrixByEll ?? { "": g.matrix };
  const nb = Object.entries(kinds).map(([l, M]) => {
    const items = M[i].map((m, k) => [k, m]).filter(([, m]) => m > 0);
    return h("div", { class: "nb-row" }, h("span", { class: "nb-key" }, l ? `ℓ = ${l}` : "→"),
      items.flatMap(([k, m], idx) => [idx ? ", " : "", link(k, m > 1 ? ` ×${m}` : "")]));
  });
  // vertices on the same A with a different polarization
  const A = g.vertices?.[i]?.A;
  const sibs = A != null && g.encoding?.groups
    ? g.vertices.map((v, k) => [v, k]).filter(([v, k]) => k !== i && v?.A === A).map(([, k]) => k) : [];
  const swaps = g.swapMatrix ? g.swapMatrix[i].map((m, k) => [k, m]).filter(([, m]) => m > 0).map(([k]) => k) : [];
  box.replaceChildren(...[
    h("div", { class: "insp-head" }, h("strong", {}, "Vertex: ", label(i)),
      h("button", { type: "button", class: "link", onclick: () => { box.hidden = true; go(null); } }, "close")),
    h("dl", { class: "meta" }, rows),
    h("div", { class: "nb" }, h("div", { class: "nb-title" }, "Out-neighbours"), nb),
    sibs.length ? h("div", { class: "nb" }, h("div", { class: "nb-title" }, "Other polarizations on the same A"),
      h("div", { class: "nb-row" }, sibs.flatMap((k, idx) => [idx ? ", " : "", link(k)]))) : null,
    swaps.length ? h("div", { class: "nb" }, h("div", { class: "nb-title" }, "Polarization swaps"),
      h("div", { class: "nb-row" }, swaps.flatMap((k, idx) => [idx ? ", " : "", link(k)]))) : null,
  ].filter(Boolean));
}

// ---------- local expansion simulation ----------
let sim = null;
function stopSim() { sim?.stop(); }

function setupSimulation(box, view, g, e) {
  const A = g.matrix, n = A.length;
  const d = A[0].reduce((s, x) => s + x, 0);
  const spec = (g.spectrum ?? []).map(([re]) => re).sort((x, y) => y - x);
  const lambda2 = e.lambda2 ?? (spec.length > 1 ? Math.max(...spec.slice(1).map(Math.abs)) : null);
  const lambdaSecond = e.lambda_second ?? (spec.length > 1 ? spec[1] : null);
  const cheeger = cheegerLowerBound(d, lambdaSecond);
  let mode = "walk", start = Math.floor(Math.random() * n), step = 0, timer = null, data = null;

  const label = (i) => g.vertexShort?.[i] ?? g.vertexLabels?.[i] ?? String(i);
  const modeBtns = ["walk", "bfs"].map((m) => h("button", { type: "button", class: "seg", "aria-pressed": String(m === mode),
    onclick: () => { mode = m; modeBtns.forEach((b, k) => b.setAttribute("aria-pressed", String(["walk", "bfs"][k] === m))); reset(); } },
    m === "walk" ? "Random walk" : "BFS balls"));
  const startLabel = h("span", { class: "mono" });
  const playBtn = h("button", { type: "button", onclick: () => (timer ? pause() : play()) }, "▶ Play");
  const stepBtn = h("button", { type: "button", onclick: () => { pause(); advance(); } }, "Step");
  const resetBtn = h("button", { type: "button", onclick: () => { pause(); step = 0; render(); } }, "Reset");
  const randBtn = h("button", { type: "button", class: "link", onclick: () => setStart(Math.floor(Math.random() * n)) }, "random start");
  const status = h("p", { class: "sim-status", "aria-live": "polite" });
  const chart = h("div", { class: "viz" });
  const note = h("p", { class: "sim-note" });
  box.replaceChildren(
    h("div", { class: "seg-row" }, modeBtns),
    h("p", { class: "sim-start" }, "Start at ", startLabel, " · ", randBtn, " · or click a vertex"),
    h("div", { class: "sim-controls" }, playBtn, stepBtn, resetBtn),
    status, chart, note);

  function compute() {
    if (mode === "bfs") data = ballGrowth(A, start);
    else {
      // Run long enough for the spectral bound to fall to ~1e-6, capped.
      const c = 0.5 * Math.sqrt(n);
      const rate = lambda2 != null && lambda2 < d ? lambda2 / d : 0.9;
      const T = Math.max(10, Math.min(150, Math.ceil(Math.log(1e-6 / c) / Math.log(rate))));
      data = walkSimulation(A, start, T, lambda2);
    }
  }
  const maxStep = () => (mode === "bfs" ? data.rows.length - 1 : data.tv.length - 1);

  function render() {
    startLabel.textContent = label(start);
    if (mode === "bfs") {
      const row = data.rows[step];
      if (step === 0 && !timer) view.shade(null, start);  // keep the plain drawing until it runs
      else view.shade(data.dist.map((x) => (x <= step ? 1 - (0.6 * x) / (step + 1) : 0)), start);
      const small = row.ball <= n / 2;
      status.textContent = `r = ${step}: |B_r| = ${row.ball} of ${n}, next sphere ${row.sphere}, ` +
        `e(B, Bᶜ)/|B| = ${row.expansion.toFixed(3)}` +
        (cheeger != null && small ? ` (Cheeger lower bound ${cheeger.toFixed(3)})` : "");
      lineChart(chart, [
        { values: data.rows.map((r) => r.ball), label: "|B_r|", cls: "s0" },
        { values: data.rows.map((r) => Math.min(r.treeBound, n * 10)), label: `${d}-regular tree`, cls: "s1", dashed: true },
        { values: data.rows.map(() => n), label: `n = ${n}`, cls: "s2", dashed: true },
      ], { xLabel: "radius r", logY: true, yMin: 1, marker: step });
      const full = data.rows.length - 1;
      note.textContent = `Balls follow the tree while the graph looks locally like a tree, then saturate at n. ` +
        `The ball fills the whole graph at r = ${full} (eccentricity of this start vertex).`;
    } else {
      const p = data.dists[step], mx = Math.max(...p);
      if (step === 0 && !timer) view.shade(null, start);
      else view.shade(p.map((x) => x / mx), start);
      const mt = mixingTime(data.tv, 0.25), mb = data.bound ? mixingTime(data.bound, 0.25) : null;
      status.textContent = `t = ${step}: ‖Pᵗ(x,·) − π‖_TV = ${data.tv[step].toExponential(2)}` +
        (data.bound ? `, spectral bound ${data.bound[step].toExponential(2)}` : "");
      lineChart(chart, [
        { values: data.tv, label: "distance to stationary (TV)", cls: "s0" },
        ...(data.bound ? [{ values: data.bound, label: "½√((1−π(x))/π(x)) (λ₂/d)ᵗ", cls: "s1", dashed: true }] : []),
      ], { xLabel: "steps t", logY: true, marker: step });
      note.textContent = `Mixing time to TV ≤ 1/4 from this vertex: ${mt ?? "> " + maxStep()} steps` +
        (mb != null ? `; the spectral bound guarantees ≤ ${mb}.` : ".") +
        (data.reversible ? "" : " (Walk is not reversible, so the bound is only indicative.)") +
        " Vertex size and shade show the walk's probability mass.";
    }
    playBtn.textContent = timer ? "❚❚ Pause" : step >= maxStep() ? "↺ Replay" : "▶ Play";
  }
  function advance() { if (step < maxStep()) { step++; render(); } else pause(); }
  function play() {
    if (step >= maxStep()) step = 0;
    timer = setInterval(advance, mode === "bfs" ? 700 : 250);
    render();
  }
  function pause() { clearInterval(timer); timer = null; render(); }
  function reset() { clearInterval(timer); timer = null; step = 0; compute(); render(); }
  function setStart(i) { start = i; reset(); }
  reset();
  return { setStart, stop: () => { clearInterval(timer); timer = null; view.shade(null); } };
}

function closeDetail() {
  stopSim();
  $("#detail").hidden = true;
  document.body.classList.remove("has-detail");
  selectedId = null;
  history.replaceState(null, "", location.pathname + location.search);
  update(false);
}

// ---------- boot ----------
async function main() {
  let lastErr;
  for (const cand of CANDIDATE_INDEXES) {
    INDEX_URL = new URL(cand, location.href).href;
    try { db = await loadIndex(INDEX_URL); break; } catch (err) { lastErr = err; }
  }
  if (!db) {
    $("#status").textContent = `${lastErr.message}. If you opened this file directly, serve the repo over HTTP (see README).`;
    $("#status").classList.add("error");
    return;
  }
  $("#status").textContent = [db.meta.description, db.meta.generated && `Generated ${db.meta.generated}.`].filter(Boolean).join(" ");
  state = queryToState(location.search, db.fields);
  visibleCols = loadColumns();
  buildFilters();
  renderColumnPicker();
  $("#search").value = state.search;
  $("#search").addEventListener("input", (ev) => { state.search = ev.target.value; update(); });
  $("#reset").addEventListener("click", () => {
    state = { numeric: {}, sets: {}, setFilters: {}, bools: {}, search: "", sort: null };
    $("#search").value = "";
    buildFilters(); update();
  });
  $("#csv").addEventListener("click", () => {
    const cols = db.fields.filter((f) => !f.hidden);
    const blob = new Blob([toCSV(lastRows, cols)], { type: "text/csv" });
    const a = h("a", { href: URL.createObjectURL(blob), download: "ssig_db_filtered.csv" });
    document.body.append(a); a.click(); a.remove();
  });
  $("#detail-close").addEventListener("click", closeDetail);
  $("#random").addEventListener("click", () => {
    if (!lastRows.length) return;
    const e = lastRows[Math.floor(Math.random() * lastRows.length)];
    openDetail(e);
  });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && !$("#detail").hidden) closeDetail(); });
  update(false);
  const hashId = decodeURIComponent(location.hash.slice(1));
  const hit = hashId && db.entries.find((e) => e.id === hashId);
  if (hit) openDetail(hit);
}
main();
