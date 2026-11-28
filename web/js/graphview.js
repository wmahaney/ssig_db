// Small SVG renderers for the detail panel: a force-directed drawing of the
// graph and a plot of the spectrum in the complex plane.
const NS = "http://www.w3.org/2000/svg";
const el = (tag, attrs = {}) => {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  return n;
};

// Deterministic PRNG so the same graph always gets the same picture.
function rng(seed) {
  let s = seed >>> 0 || 1;
  return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 2 ** 32);
}

// groups (optional): group id per vertex; same-group vertices attract, so
// e.g. polarizations on the same abelian variety A sit together.
export function layout(adj, iters = 400, groups = null) {
  const n = adj.length;
  const rand = rng(n * 7919 + 17);
  const pos = Array.from({ length: n }, (_, i) => {
    const t = (2 * Math.PI * i) / n;
    return [Math.cos(t) + 0.1 * rand(), Math.sin(t) + 0.1 * rand()];
  });
  const edges = [];
  for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) if (adj[i][j] || adj[j][i]) edges.push([i, j]);
  const pulls = [...edges];
  if (groups) for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++)
    if (groups[i] != null && groups[i] === groups[j]) pulls.push([i, j], [i, j], [i, j]);
  const k = 1 / Math.sqrt(Math.max(n, 1));
  let temp = 0.2;
  for (let it = 0; it < iters; it++) {
    const disp = pos.map(() => [0, 0]);
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
      const dx = pos[i][0] - pos[j][0], dy = pos[i][1] - pos[j][1];
      const d = Math.hypot(dx, dy) || 1e-6, f = (k * k) / d;
      disp[i][0] += (dx / d) * f; disp[i][1] += (dy / d) * f;
      disp[j][0] -= (dx / d) * f; disp[j][1] -= (dy / d) * f;
    }
    for (const [i, j] of pulls) {
      const dx = pos[i][0] - pos[j][0], dy = pos[i][1] - pos[j][1];
      const d = Math.hypot(dx, dy) || 1e-6, f = (d * d) / k;
      disp[i][0] -= (dx / d) * f; disp[i][1] -= (dy / d) * f;
      disp[j][0] += (dx / d) * f; disp[j][1] += (dy / d) * f;
    }
    for (let i = 0; i < n; i++) {
      const d = Math.hypot(...disp[i]) || 1e-6, s = Math.min(d, temp) / d;
      pos[i][0] += disp[i][0] * s; pos[i][1] += disp[i][1] * s;
    }
    temp *= 0.99;
  }
  return { pos, edges };
}

function convexHull(pts) {
  const p = [...pts].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  if (p.length < 3) return p;
  const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lower = [], upper = [];
  for (const q of p) { while (lower.length >= 2 && cross(lower.at(-2), lower.at(-1), q) <= 0) lower.pop(); lower.push(q); }
  for (const q of p.reverse()) { while (upper.length >= 2 && cross(upper.at(-2), upper.at(-1), q) <= 0) upper.pop(); upper.push(q); }
  return lower.slice(0, -1).concat(upper.slice(0, -1));
}

// Visual encoding of (A, λ) vertices (see vertexEncoding in data.js):
//   shape  = kind (circle: Jacobian or g = 1; square: product E1 × E2)
//   colour = polarization class/type, when the graph has more than one
//   halo   = vertices on the same underlying A, when there is more than one A
//   dashed = polarization-swap edges (adjacency_by_kind.swap), toggleable
// Returns a handle: shade(values, start) for animations, select(i) to mark
// the inspected vertex. onVertexClick(i) fires on click.
export function drawGraph(container, graph, { maxVertices = 400, onVertexClick } = {}) {
  container.replaceChildren();
  const adj = graph.matrix;
  if (!adj) { container.textContent = "No adjacency data in this graph file."; return null; }
  const n = adj.length;
  if (n > maxVertices) { container.textContent = `${n} vertices is too many to draw here.`; return null; }
  const enc = graph.encoding ?? {};
  const { pos, edges } = layout(adj, 400, enc.groups);
  const xs = pos.map((p) => p[0]), ys = pos.map((p) => p[1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const W = 360, H = 300, pad = 24;
  const sx = (x) => pad + ((x - x0) / (x1 - x0 || 1)) * (W - 2 * pad);
  const sy = (y) => pad + ((y - y0) / (y1 - y0 || 1)) * (H - 2 * pad);
  const P = pos.map(([x, y]) => [sx(x), sy(y)]);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "graph-svg", role: "img",
                          "aria-label": `Drawing of a graph with ${n} vertices` });

  if (enc.groups) {
    const byGroup = new Map();
    enc.groups.forEach((gid, i) => { if (gid != null) byGroup.set(gid, [...(byGroup.get(gid) ?? []), P[i]]); });
    for (const pts of byGroup.values()) {
      const hull = convexHull(pts);
      svg.append(el("path", { d: "M" + hull.map((q) => q.join(",")).join("L") + "Z", class: "halo" }));
    }
  }

  // With per-degree adjacency, draw one line per degree present, offset
  // sideways so parallel edges of different degrees stay visible.
  const byEll = graph.matrixByEll && Object.keys(graph.matrixByEll).length > 1 ? graph.matrixByEll : null;
  const ells = byEll ? Object.keys(byEll).sort((a, b) => a - b) : [];
  for (const [i, j] of edges) {
    const [[x1, y1], [x2, y2]] = [P[i], P[j]];
    if (!byEll) {
      const m = Math.max(adj[i][j], adj[j][i]);
      svg.append(el("line", { x1, y1, x2, y2, class: "edge", "stroke-width": 1 + 0.8 * (m - 1) }));
      continue;
    }
    const present = ells.filter((l) => byEll[l][i][j] || byEll[l][j][i]);
    const len = Math.hypot(x2 - x1, y2 - y1) || 1, nx = -(y2 - y1) / len, ny = (x2 - x1) / len;
    present.forEach((l, k) => {
      const off = (k - (present.length - 1) / 2) * 2.2;
      const m = Math.max(byEll[l][i][j], byEll[l][j][i]);
      svg.append(el("line", { x1: x1 + nx * off, y1: y1 + ny * off, x2: x2 + nx * off, y2: y2 + ny * off,
        class: `edge edge-c${ells.indexOf(l) % 6}`, "stroke-width": 1 + 0.8 * (m - 1) }));
    });
  }
  const swapLayer = el("g", { class: "swap-layer" });
  if (graph.swapMatrix) {
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++)
      if (graph.swapMatrix[i][j] || graph.swapMatrix[j][i])
        swapLayer.append(el("line", { x1: P[i][0], y1: P[i][1], x2: P[j][0], y2: P[j][1], class: "swap-edge" }));
    svg.append(swapLayer);
  }

  const r = n > 60 ? 3 : 5;
  const marks = [];
  P.forEach(([x, y], i) => {
    if (adj[i][i]) svg.append(el("circle", { cx: x, cy: y - r - 3, r: r + 1, class: "loop" }));
    const square = enc.shapes?.[i] === "square";
    const c = square
      ? el("rect", { x: x - r, y: y - r, width: 2 * r, height: 2 * r, class: "vertex" })
      : el("circle", { cx: x, cy: y, r, class: "vertex" });
    if (enc.colors?.[i] != null) c.classList.add(`vc${enc.colors[i] % 6}`);
    c.dataset.cx = x; c.dataset.cy = y;
    marks.push(c);
    if (onVertexClick) { c.style.cursor = "pointer"; c.addEventListener("click", () => onVertexClick(i)); }
    const t = el("title");
    t.textContent = (graph.vertexLabels?.[i] ?? String(i)) + (adj[i][i] ? ` (${adj[i][i]} loop${adj[i][i] > 1 ? "s" : ""})` : "");
    c.append(t);
    svg.append(c);
  });
  container.append(svg);

  const legendItems = [
    ...ells.map((l) => `<i class="sw edge-c${ells.indexOf(l) % 6}"></i>ℓ = ${l}`),
    ...(enc.legend ?? []),
  ];
  if (legendItems.length || graph.swapMatrix) {
    const legend = document.createElement("div");
    legend.className = "legend";
    for (const html of legendItems) { const s = document.createElement("span"); s.innerHTML = html; legend.append(s); }
    if (graph.swapMatrix) {
      const lab = document.createElement("label");
      lab.className = "swap-toggle";
      const cb = document.createElement("input");
      cb.type = "checkbox"; cb.checked = true;
      cb.addEventListener("change", () => { swapLayer.style.display = cb.checked ? "" : "none"; });
      lab.append(cb, " polarization swaps ", Object.assign(document.createElement("i"), { className: "sw swap" }));
      legend.append(lab);
    }
    container.append(legend);
  }

  const setSize = (c, s) => {
    const x = +c.dataset.cx, y = +c.dataset.cy;
    if (c.tagName === "rect") { c.setAttribute("x", x - s); c.setAttribute("y", y - s); c.setAttribute("width", 2 * s); c.setAttribute("height", 2 * s); }
    else c.setAttribute("r", s);
  };
  return {
    circles: marks,
    shade(values, start = null) {
      marks.forEach((c, i) => {
        const v = values?.[i];
        c.classList.toggle("dim", values != null && !(v > 0));
        c.classList.toggle("start", i === start);
        c.setAttribute("fill-opacity", values == null || !(v > 0) ? "" : String(0.25 + 0.75 * Math.min(1, v)));
        setSize(c, values == null ? r : r * (0.7 + 0.9 * Math.min(1, Math.sqrt(Math.max(0, v ?? 0)))));
      });
    },
    select(i) { marks.forEach((c, k) => c.classList.toggle("selected", k === i)); },
  };
}

// Minimal SVG line chart. series: [{ values: number[], label, cls, dashed }].
// x runs over array indices. logY plots log10 (values ≤ 0 are skipped).
export function lineChart(container, series, { xLabel = "", yLabel = "", logY = false, yMin = null, marker = null } = {}) {
  container.replaceChildren();
  const W = 360, H = 190, L = 40, R = 10, T = 10, B = 30;
  const tf = (v) => (logY ? (v > 0 ? Math.log10(v) : null) : v);
  const all = series.flatMap((s) => s.values.map(tf)).filter((v) => v != null && Number.isFinite(v));
  const xMax = Math.max(1, ...series.map((s) => s.values.length - 1));
  let y0 = yMin != null ? tf(yMin) : Math.min(...all), y1 = Math.max(...all);
  if (y1 - y0 < 1e-9) { y1 += 1; y0 -= logY ? 1 : 0; }
  const sx = (x) => L + (x / xMax) * (W - L - R);
  const sy = (y) => T + (1 - (y - y0) / (y1 - y0)) * (H - T - B);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart-svg", role: "img", "aria-label": yLabel });
  svg.append(el("line", { x1: L, x2: W - R, y1: H - B, y2: H - B, class: "axis" }));
  svg.append(el("line", { x1: L, x2: L, y1: T, y2: H - B, class: "axis" }));
  const tick = (x, y, txt, anchor = "middle") => { const t = el("text", { x, y, class: "tick", "text-anchor": anchor }); t.textContent = txt; svg.append(t); };
  const xStep = Math.max(1, Math.ceil(xMax / 8));
  for (let x = 0; x <= xMax; x += xStep) tick(sx(x), H - B + 13, String(x));
  const yTicks = logY
    ? Array.from({ length: Math.floor(y1) - Math.ceil(y0) + 1 }, (_, k) => Math.ceil(y0) + k).filter((_, k, a) => a.length <= 6 || k % Math.ceil(a.length / 6) === 0)
    : [y0, (y0 + y1) / 2, y1];
  for (const y of yTicks) tick(L - 5, sy(y) + 3, logY ? `1e${y}` : String(+y.toFixed(2)), "end");
  tick((L + W - R) / 2, H - 3, xLabel);
  if (marker != null) svg.append(el("line", { x1: sx(marker), x2: sx(marker), y1: T, y2: H - B, class: "marker" }));
  for (const s of series) {
    const pts = s.values.map((v, x) => [x, tf(v)]).filter(([, y]) => y != null && Number.isFinite(y));
    if (!pts.length) continue;
    svg.append(el("polyline", { points: pts.map(([x, y]) => `${sx(x)},${sy(Math.max(y0, Math.min(y1, y)))}`).join(" "),
      class: `series ${s.cls ?? ""}`, fill: "none", "stroke-dasharray": s.dashed ? "4 3" : "" }));
  }
  container.append(svg);
  const legend = document.createElement("div");
  legend.className = "legend";
  for (const s of series) {
    const sp = document.createElement("span");
    sp.innerHTML = `<i class="sw ${s.cls ?? ""}${s.dashed ? " dashed" : ""}"></i>`;
    sp.append(s.label);
    legend.append(sp);
  }
  container.append(legend);
}

// spectrum: array of [re, im]; degree d.
// heckeBound = Σ_{ℓ∈L} 2√ℓ (Deligne/Ramanujan–Petersson bound for the Hecke
// operator; shaded band). ramBound = 2√(d−1) (graph Ramanujan bound; ticks).
// They coincide when |L| = 1.
export function drawSpectrum(container, spectrum, degree, heckeBound, ramBound) {
  const bound = heckeBound;
  container.replaceChildren();
  if (!spectrum?.length) { container.textContent = "No spectrum stored for this graph."; return; }
  const W = 360, H = 200, pad = 26;
  const R = Math.max(degree ?? 0, ...spectrum.map(([a, b]) => Math.hypot(a, b))) * 1.08 || 1;
  const sx = (x) => W / 2 + (x / R) * (W / 2 - pad);
  const hasImag = spectrum.some(([, b]) => Math.abs(b) > 1e-6);
  const yScale = hasImag ? (H / 2 - pad) / R : 0;
  const cy = H / 2;
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "spec-svg", role: "img",
                          "aria-label": "Eigenvalues of the adjacency matrix" });
  svg.append(el("line", { x1: pad / 2, x2: W - pad / 2, y1: cy, y2: cy, class: "axis" }));
  if (bound != null) {
    svg.append(el("rect", { x: sx(-bound), y: cy - 14, width: sx(bound) - sx(-bound), height: 28, class: "ram-band" }));
    for (const b of [-bound, bound]) {
      const t = el("text", { x: sx(b), y: cy + 30, class: "tick", "text-anchor": "middle" });
      t.textContent = `${b < 0 ? "−" : ""}${ramBound != null && Math.abs(ramBound - bound) > 1e-6 ? "Σ2√ℓ" : "2√ℓ"}`;
      svg.append(t);
    }
  }
  if (ramBound != null && (bound == null || Math.abs(ramBound - bound) > 1e-6)) {
    for (const b of [-ramBound, ramBound]) {
      svg.append(el("line", { x1: sx(b), x2: sx(b), y1: cy - 18, y2: cy + 18, class: "ram-tick" }));
      const t = el("text", { x: sx(b), y: cy + 44, class: "tick", "text-anchor": "middle" });
      t.textContent = `${b < 0 ? "−" : ""}2√(d−1)`;
      svg.append(t);
    }
  }
  for (const d of degree != null ? [degree, -degree] : []) {
    svg.append(el("line", { x1: sx(d), x2: sx(d), y1: cy - 8, y2: cy + 8, class: "axis" }));
    const t = el("text", { x: sx(d), y: cy - 14, class: "tick", "text-anchor": "middle" });
    t.textContent = d > 0 ? `${d}` : `−${-d}`;
    svg.append(t);
  }
  for (const [a, b] of spectrum) {
    const c = el("circle", { cx: sx(a), cy: cy - b * yScale, r: 3.5, class: "eig" });
    const t = el("title"); t.textContent = b ? `${a.toFixed(4)} ${b < 0 ? "−" : "+"} ${Math.abs(b).toFixed(4)}i` : a.toFixed(4);
    c.append(t);
    svg.append(c);
  }
  container.append(svg);
}
