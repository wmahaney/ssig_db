// Data-loading layer. The UI only ever sees *normalized* records produced here,
// so if the on-disk schema changes, only this file needs to change.
// See docs/DATA_FORMAT.md for the format this reads.

export const DIMENSION_NAMES = {
  1: "Elliptic curves",
  2: "Surfaces",
  3: "Threefolds",
  4: "Fourfolds",
};

// Known fields: label, type and display hints. Unknown fields in the data are
// still shown and filterable; their type is inferred.
export const KNOWN_FIELDS = {
  id:              { label: "ID", type: "string" },
  dimension:       { label: "g", type: "int", title: "Dimension of the abelian varieties" },
  p:               { label: "p", type: "int", title: "Characteristic" },
  L:               { label: "L", type: "set", title: "Set of isogeny degrees, e.g. {2, 3}" },
  N:               { label: "N", type: "int", title: "Level: GL₂(ℤ/Nℤ) level structure modulus (1 = none)" },
  level_structure: { label: "Level structure", type: "category" },
  num_vertices:    { label: "Vertices", type: "int" },
  num_arcs:        { label: "Arcs", type: "int", title: "Directed edges, with multiplicity" },
  num_edges:       { label: "Edges", type: "int" },
  degree:          { label: "Degree", type: "int" },
  lambda2:         { label: "λ₂", type: "float", title: "Largest non-trivial |eigenvalue|" },
  spectral_gap:    { label: "Spectral gap", type: "float", title: "degree − λ₂" },
  ramanujan_bound: { label: "Ramanujan bound", type: "float", title: "2√(degree − 1)" },
  is_ramanujan:    { label: "Ramanujan", type: "bool" },
  diameter:        { label: "Diameter", type: "int" },
  girth:           { label: "Girth", type: "int" },
  num_loops:       { label: "Loops", type: "int" },
  num_multi_edges: { label: "Multi-edges", type: "int" },
  is_symmetric:    { label: "Symmetric", type: "bool" },
  num_directed_edges: { label: "Directed edges", type: "int" },
  num_loop_vertices:  { label: "Loop vertices", type: "int" },
  is_simple:       { label: "Simple", type: "bool" },
  mass:            { label: "Mass", type: "float", title: "Σ 1/|Aut(E)|" },
  lambda_min:      { label: "λ_min", type: "float", title: "Smallest eigenvalue" },
  one_sided_gap:   { label: "One-sided gap", type: "float" },
  graph_file:      { label: "Graph file", type: "string", hidden: true },
  lambda_second:   { label: "λ₂ (signed)", type: "float", title: "Signed second-largest eigenvalue" },
  num_fp_vertices: { label: "F_p vertices", type: "int", title: "Vertices with j in F_p" },
  has_j0:          { label: "Has j=0", type: "bool" },
  has_j1728:       { label: "Has j=1728", type: "bool" },
  p_mod_12:        { label: "p mod 12", type: "int" },
  source:          { label: "Source", type: "category" },
  polarization:    { label: "Polarization", type: "category" },
  mu:              { label: "μ", type: "category", title: "μ for μ-isogeny graphs (real multiplication / higher dimension)" },
  rm_disc:         { label: "RM disc", type: "int", title: "Discriminant of the real field for μ" },
  mu_norm:         { label: "N(μ)", type: "int", title: "Norm of μ" },
  hecke_bound:     { label: "Hecke bound", type: "float", title: "Σ_{ℓ∈L} 2√ℓ" },
  L_label:         { label: "L label", type: "string", hidden: true },
};

const ALIASES = { l: "ell", ℓ: "ell", g: "dimension", dim: "dimension", level: "N", μ: "mu" };

export function normalizeEntry(raw) {
  const e = {};
  for (const [k, v] of Object.entries(raw)) e[ALIASES[k] ?? k] = v;
  if (e.dimension == null) e.dimension = 1;
  if (e.polarization == null && e.dimension === 1) e.polarization = "principal";
  if (e.level_structure == null || e.level_structure === "") e.level_structure = "none";
  // Schema v1 data used L for the level and ell for the single degree.
  // Now L is the set of isogeny degrees and N the level modulus.
  if (!Array.isArray(e.L)) {
    if (e.N == null && typeof e.L === "number") e.N = e.L;
    e.L = e.ell != null ? [e.ell] : e.L == null ? null : [e.L];
  }
  if (Array.isArray(e.L)) e.L = [...e.L].sort((a, b) => a - b);
  delete e.ell;
  if (e.N == null) e.N = e.level_structure === "none" ? 1 : null;
  if (e.spectral_gap == null && e.degree != null && e.lambda2 != null) e.spectral_gap = e.degree - e.lambda2;
  if (e.id == null) e.id = `g${e.dimension}-p${e.p}-L${(e.L ?? []).join("_")}-N${e.N ?? ""}`;
  return e;
}

function inferType(values) {
  const vs = values.filter((v) => v !== null && v !== undefined);
  if (!vs.length) return "string";
  if (vs.every((v) => typeof v === "boolean")) return "bool";
  if (vs.every((v) => Array.isArray(v) && v.every((x) => typeof x === "number"))) return "set";
  if (vs.every((v) => typeof v === "number")) return vs.every(Number.isInteger) ? "int" : "float";
  if (vs.every((v) => typeof v === "string") && new Set(vs).size <= 30) return "category";
  return "string";
}

// Field descriptors for every key present in the data, known fields first.
export function describeFields(entries) {
  const keys = new Set();
  for (const e of entries) for (const k of Object.keys(e)) keys.add(k);
  const ordered = [...Object.keys(KNOWN_FIELDS).filter((k) => keys.has(k)),
                   ...[...keys].filter((k) => !(k in KNOWN_FIELDS)).sort()];
  return ordered
    .map((key) => {
      const values = entries.map((e) => e[key]);
      const meta = KNOWN_FIELDS[key] ?? {};
      const type = meta.type ?? inferType(values);
      return { key, label: meta.label ?? key, title: meta.title ?? "", type, hidden: !!meta.hidden };
    })
    // nested objects / non-numeric lists are not table columns; number lists are "set"
    .filter((f) => f.type === "set" || !entries.some((e) => e[f.key] !== null && typeof e[f.key] === "object"));
}

export function resolveUrl(base, rel) {
  return new URL(rel, new URL(base, globalThis.location?.href ?? "http://localhost/")).href;
}

// Loads the index. Supports an optional sharded layout: if the index has
// `shards: ["index-g1.json", ...]` instead of `entries`, each shard is fetched.
export async function loadIndex(indexUrl) {
  const res = await fetch(indexUrl);
  if (!res.ok) throw new Error(`Could not load ${indexUrl} (${res.status})`);
  const doc = await res.json();
  let raw = Array.isArray(doc) ? doc : doc.entries ?? [];
  if (doc.shards) {
    const parts = await Promise.all(doc.shards.map(async (s) => {
      const r = await fetch(resolveUrl(indexUrl, s));
      if (!r.ok) throw new Error(`Could not load shard ${s} (${r.status})`);
      const j = await r.json();
      return Array.isArray(j) ? j : j.entries ?? [];
    }));
    raw = raw.concat(...parts);
  }
  const entries = raw.map(normalizeEntry);
  return {
    meta: { schemaVersion: doc.schema_version ?? null, generated: doc.generated ?? null,
            description: doc.description ?? "" },
    entries,
    fields: describeFields(entries),
  };
}

// graph_file paths are relative to the repository root, which is taken to be
// the parent of the directory holding the index (i.e. index at data/index.json).
export function graphUrl(indexUrl, entry) {
  return entry.graph_file ? resolveUrl(new URL("..", resolveUrl(indexUrl, ".")).href, entry.graph_file) : null;
}

// Graph files store adjacency as out-neighbour lists: adjacency[i] lists the
// ell+1 targets of vertex i with repetition, so A[i][k] = count of k in it.
// Eigenvalues are real ("eigenvalues", descending). Vertices are [a, b]
// meaning j = a + b t. Optional adjacency_by_ell: {"2": lists, "3": lists}
// gives the same per isogeny degree. normalizeGraph turns this into what graphview.js draws:
// { matrix, vertexLabels, spectrum: [[re, im]], fieldLabel }.
export function normalizeGraph(g) {
  if (!g) return null;
  const adj = g.adjacency;
  let matrix = null;
  if (Array.isArray(adj)) {
    const n = adj.length;
    matrix = adj.map((row) => {
      const out = new Array(n).fill(0);
      for (const k of row) out[k]++;
      return out;
    });
  }
  const vertexLabels = (g.vertices ?? []).map((v) => {
    if (!Array.isArray(v)) return String(v);
    const [a, b] = v;
    return b ? (a ? `${a} + ${b}t` : `${b}t`) : String(a);
  });
  let spectrum = null;
  if (Array.isArray(g.eigenvalues)) spectrum = g.eigenvalues.map((x) => (Array.isArray(x) ? x : [x, 0]));
  else if (Array.isArray(g.spectrum)) spectrum = g.spectrum.map((x) => (Array.isArray(x) ? x : [x, 0]));
  let fieldLabel = "";
  if (typeof g.field === "string") fieldLabel = g.field;
  else if (g.field?.modulus_str) fieldLabel = `j-invariants in F_p[t]/(${g.field.modulus_str})`;
  const toMatrix = (lists) => lists.map((row) => {
    const out = new Array(lists.length).fill(0);
    for (const k of row) out[k]++;
    return out;
  });
  const matrixByEll = g.adjacency_by_ell
    ? Object.fromEntries(Object.entries(g.adjacency_by_ell).map(([l, lists]) => [l, toMatrix(lists)]))
    : null;
  return { ...g, matrix, matrixByEll, vertexLabels, spectrum, fieldLabel };
}

export async function loadGraph(indexUrl, entry) {
  if (!entry.graph_file) return null;
  const res = await fetch(graphUrl(indexUrl, entry));
  if (!res.ok) throw new Error(`Could not load ${entry.graph_file} (${res.status})`);
  return normalizeGraph(await res.json());
}
