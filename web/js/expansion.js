// Local expansion on an isogeny graph: pure math, no DOM (unit-tested in Node).
//
// A is the n×n adjacency matrix with multiplicity (A[i][j] = number of
// isogenies i -> j), every row summing to the degree d. Supersingular
// isogeny graphs are not quite symmetric at j = 0, 1728, but they are
// reversible: w_i A_ij = w_j A_ji with w_i ∝ 1/|Aut(E_i)| (Brandt matrices).

export function degreeOf(A) {
  return A.length ? A[0].reduce((s, x) => s + x, 0) : 0;
}

// BFS distances from s along directed edges (the graphs are strongly connected).
export function bfsDistances(A, s) {
  const n = A.length, dist = new Array(n).fill(Infinity);
  dist[s] = 0;
  let frontier = [s];
  while (frontier.length) {
    const next = [];
    for (const u of frontier) for (let v = 0; v < n; v++)
      if (A[u][v] && dist[v] === Infinity) { dist[v] = dist[u] + 1; next.push(v); }
    frontier = next;
  }
  return dist;
}

// Growth of balls B_r(s) for r = 0..eccentricity(s).
//   ball:          |B_r|
//   sphere:        |S_{r+1}| = |B_{r+1} \ B_r|  (vertex boundary)
//   edgeBoundary:  e(B_r, B_r^c) = Σ_{i∈B_r, j∉B_r} A_ij
//   expansion:     e(B_r, B_r^c) / |B_r|
//   treeBound:     |B_r| in the infinite d-regular tree, 1 + d((d-1)^r - 1)/(d-2),
//                  the most any d-regular graph can reach.
export function ballGrowth(A, s) {
  const n = A.length, d = degreeOf(A), dist = bfsDistances(A, s);
  const ecc = Math.max(...dist.filter(Number.isFinite));
  const rows = [];
  let tree = 1, sphereTree = 1;
  for (let r = 0; r <= ecc; r++) {
    if (r > 0) { sphereTree = r === 1 ? d : sphereTree * (d - 1); tree += sphereTree; }
    let ball = 0, sphere = 0, eb = 0;
    for (let i = 0; i < n; i++) {
      if (dist[i] <= r) {
        ball++;
        for (let j = 0; j < n; j++) if (dist[j] > r) eb += A[i][j];
      } else if (dist[i] === r + 1) sphere++;
    }
    rows.push({ r, ball, sphere, edgeBoundary: eb, expansion: eb / ball, treeBound: Math.min(tree, Infinity) });
  }
  return { dist, rows, n, d };
}

// Stationary distribution of the simple random walk P = A/d. For a
// reversible A it is proportional to w with w_i A_ij = w_j A_ji, found along
// a BFS tree; detailed balance is then checked on every edge. If it fails
// (non-reversible input) fall back to power iteration on the lazy walk.
export function stationary(A) {
  const n = A.length;
  const w = new Array(n).fill(0);
  w[0] = 1;
  const queue = [0];
  while (queue.length) {
    const i = queue.shift();
    for (let j = 0; j < n; j++) if (A[i][j] && !w[j] && A[j][i]) { w[j] = (w[i] * A[i][j]) / A[j][i]; queue.push(j); }
  }
  let ok = w.every((x) => x > 0);
  for (let i = 0; ok && i < n; i++) for (let j = 0; j < n; j++)
    if (Math.abs(w[i] * A[i][j] - w[j] * A[j][i]) > 1e-9 * (w[i] + w[j])) { ok = false; break; }
  if (ok) { const s = w.reduce((a, b) => a + b, 0); return { pi: w.map((x) => x / s), reversible: true }; }
  const d = degreeOf(A);
  let p = new Array(n).fill(1 / n);
  for (let it = 0; it < 100000; it++) {
    const q = walkStep(A, p, d).map((x, i) => (x + p[i]) / 2);
    const diff = q.reduce((s, x, i) => s + Math.abs(x - p[i]), 0);
    p = q;
    if (diff < 1e-15) break;
  }
  return { pi: p, reversible: false };
}

export function walkStep(A, p, d = degreeOf(A)) {
  const n = A.length, q = new Array(n).fill(0);
  for (let i = 0; i < n; i++) if (p[i]) for (let j = 0; j < n; j++) if (A[i][j]) q[j] += (p[i] * A[i][j]) / d;
  return q;
}

export function totalVariation(p, q) {
  let s = 0;
  for (let i = 0; i < p.length; i++) s += Math.abs(p[i] - q[i]);
  return s / 2;
}

// Random walk from s for T steps.
//   tv[t]    = ‖P^t(s,·) − π‖_TV
//   bound[t] = ½ √((1 − π(s)) / π(s)) · (λ₂/d)^t, the ℓ² spectral bound for a
//              reversible chain (Levin–Peres–Wilmer, Markov Chains and Mixing
//              Times, 2nd ed., Ch. 12), with λ₂ = largest non-trivial |eigenvalue|.
export function walkSimulation(A, s, T, lambda2) {
  const n = A.length, d = degreeOf(A);
  const { pi, reversible } = stationary(A);
  let p = new Array(n).fill(0);
  p[s] = 1;
  const dists = [p], tv = [totalVariation(p, pi)];
  for (let t = 1; t <= T; t++) { p = walkStep(A, p, d); dists.push(p); tv.push(totalVariation(p, pi)); }
  const c = 0.5 * Math.sqrt((1 - pi[s]) / pi[s]);
  const bound = lambda2 == null ? null : tv.map((_, t) => Math.min(1, c * (lambda2 / d) ** t));
  return { pi, reversible, dists, tv, bound, d };
}

// Smallest t with TV ≤ eps (mixing time from s), or null if not reached.
export function mixingTime(tv, eps = 0.25) {
  const t = tv.findIndex((x) => x <= eps);
  return t < 0 ? null : t;
}

// Cheeger-type lower bound on edge expansion for sets with |S| ≤ n/2:
// e(S, S^c)/|S| ≥ (d − λ_second)/2, λ_second = second-largest eigenvalue
// (Hoory–Linial–Wigderson, Bull. AMS 43 (2006), Thm 2.4). Exact for symmetric A.
export function cheegerLowerBound(d, lambdaSecond) {
  return lambdaSecond == null ? null : (d - lambdaSecond) / 2;
}
