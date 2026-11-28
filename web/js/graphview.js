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

export function layout(adj, iters = 400) {
  const n = adj.length;
  const rand = rng(n * 7919 + 17);
  const pos = Array.from({ length: n }, (_, i) => {
    const t = (2 * Math.PI * i) / n;
    return [Math.cos(t) + 0.1 * rand(), Math.sin(t) + 0.1 * rand()];
  });
  const edges = [];
  for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) if (adj[i][j] || adj[j][i]) edges.push([i, j]);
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
    for (const [i, j] of edges) {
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

export function drawGraph(container, graph, { maxVertices = 400 } = {}) {
  container.replaceChildren();
  const adj = graph.matrix;
  if (!adj) { container.textContent = "No adjacency data in this graph file."; return; }
  const n = adj.length;
  if (n > maxVertices) { container.textContent = `${n} vertices is too many to draw here.`; return; }
  const { pos, edges } = layout(adj);
  const xs = pos.map((p) => p[0]), ys = pos.map((p) => p[1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const W = 360, H = 300, pad = 24;
  const sx = (x) => pad + ((x - x0) / (x1 - x0 || 1)) * (W - 2 * pad);
  const sy = (y) => pad + ((y - y0) / (y1 - y0 || 1)) * (H - 2 * pad);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "graph-svg", role: "img",
                          "aria-label": `Drawing of a graph with ${n} vertices` });
  // With per-degree adjacency, draw one line per degree present, offset
  // sideways so parallel edges of different degrees stay visible.
  const byEll = graph.matrixByEll && Object.keys(graph.matrixByEll).length > 1 ? graph.matrixByEll : null;
  const ells = byEll ? Object.keys(byEll).sort((a, b) => a - b) : [];
  for (const [i, j] of edges) {
    const [x1, y1, x2, y2] = [sx(pos[i][0]), sy(pos[i][1]), sx(pos[j][0]), sy(pos[j][1])];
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
  const r = n > 60 ? 3 : 5;
  pos.forEach(([x, y], i) => {
    if (adj[i][i]) svg.append(el("circle", { cx: sx(x), cy: sy(y) - r - 3, r: r + 1, class: "loop" }));
    const c = el("circle", { cx: sx(x), cy: sy(y), r, class: "vertex" });
    const t = el("title"); t.textContent = `j = ${graph.vertexLabels?.[i] ?? i}` + (adj[i][i] ? ` (${adj[i][i]} loop${adj[i][i] > 1 ? "s" : ""})` : "");
    c.append(t);
    svg.append(c);
  });
  container.append(svg);
  if (byEll) {
    const legend = document.createElement("div");
    legend.className = "legend";
    for (const l of ells) {
      const s = document.createElement("span");
      s.innerHTML = `<i class="sw edge-c${ells.indexOf(l) % 6}"></i>ℓ = ${l}`;
      legend.append(s);
    }
    container.append(legend);
  }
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
