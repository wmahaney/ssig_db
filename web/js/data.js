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
// d targets of vertex i with repetition, so A[i][k] = count of k in it.
// Per-kind lists come in adjacency_by_ell / adjacency_by_kind (keys are
// degrees ℓ as strings, plus "swap" for polarization-swap edges, g ≥ 2).
// Eigenvalues are real ("eigenvalues", descending).
//
// Vertices: g = 1 → [a, b] meaning j = a + b t. g ≥ 2 → an object describing
// the pair (A, λ) (docs/SCHEMA.md item 2a):
//   { A, kind: "jacobian"|"product", hermitian: g×g strings, type: [d1..dg],
//     invariants: { igusa_clebsch: [[a,b]×4] }, factors: [[a,b],[a,b]],
//     aut_order, polarization_class }
// normalizeGraph turns this into what graphview.js draws:
//   { matrix, matrixByEll, swapMatrix, vertexLabels, vertexInfo, encoding, spectrum, fieldLabel }

export const fmtFp2 = (v) => {
  if (!Array.isArray(v)) return String(v);
  const [a, b] = v;
  const bt = b === 1 ? "t" : `${b}t`;
  return b ? (a ? `${a} + ${bt}` : bt) : String(a);
};

const levelCoeffs = (v) => {
  const out = [];
  for (let i = 2; i + 1 < v.length; i += 2) out.push(fmtFp2([v[i], v[i + 1]]));
  return out;
};

const typeLabel = (t) => (Array.isArray(t) ? `(${t.join(",")})` : t ?? null);

export function vertexLabel(v) {
  if (Array.isArray(v) && v.length > 2) return `j = ${fmtFp2(v)}, C = (${levelCoeffs(v).join(", ")})`;
  if (v == null || Array.isArray(v) || typeof v !== "object") return `j = ${fmtFp2(v)}`;
  if (v.label) return v.label;
  if (v.kind === "product" && Array.isArray(v.factors))
    return `E × E′, (j₁, j₂) = (${v.factors.map(fmtFp2).join(", ")})`;
  const ic = v.invariants?.igusa_clebsch;
  if (v.kind === "jacobian" && Array.isArray(ic)) return `Jac(C), IC = (${ic.map(fmtFp2).join(" : ")})`;
  return `${v.A ?? "A"}, λ #${v.polarization_class ?? "?"}`;
}

// Rows for the vertex inspector: [label, value] where value is a string or
// { matrix: string[][] } for the Hermitian form.
export function vertexInfo(v, weight = null) {
  if (v == null || Array.isArray(v) || typeof v !== "object") {
    const rows = [["j", fmtFp2(v)]];
    if (Array.isArray(v)) rows.push(["j ∈ F_p", v[1] ? "no" : "yes"]);
    // Level structure: entries after [a, b] are kernel polynomial coefficients of C (docs/SCHEMA.md).
    const level = Array.isArray(v) && v.length > 2;
    if (level) rows.push(["C (kernel polynomial coefficients)", levelCoeffs(v).join(", ")]);
    if (weight != null) rows.push([level ? "#Aut(E, C)/2" : "#Aut(E)/2", String(weight)]);
    return rows;
  }
  const rows = [];
  if (v.A != null) rows.push(["A", String(v.A)]);
  if (v.kind) rows.push(["Kind", v.kind === "product" ? "product E₁ × E₂ (product polarization)" : v.kind === "jacobian" ? "Jacobian of a genus-2 curve" : v.kind]);
  if (v.type) rows.push(["Polarization type", typeLabel(v.type)]);
  if (v.polarization_class != null) rows.push(["λ class on A", String(v.polarization_class)]);
  if (v.hermitian) rows.push(["Hermitian form H", { matrix: v.hermitian }]);
  if (v.factors) rows.push(["(j₁, j₂)", `(${v.factors.map(fmtFp2).join(", ")})`]);
  if (v.invariants?.igusa_clebsch) rows.push(["Igusa–Clebsch", `(${v.invariants.igusa_clebsch.map(fmtFp2).join(" : ")})`]);
  if (v.aut_order != null) rows.push(["#Aut(A, λ)", String(v.aut_order)]);
  return rows;
}

// Decide the drawing's visual encoding from the vertex objects.
export function vertexEncoding(vertices) {
  const objs = (vertices ?? []).map((v) => (v && typeof v === "object" && !Array.isArray(v) ? v : null));
  if (!objs.some(Boolean)) return {};
  const enc = { legend: [] };
  if (objs.some((v) => v?.kind === "product")) {
    enc.shapes = objs.map((v) => (v?.kind === "product" ? "square" : "circle"));
    enc.legend.push('<i class="shape-dot"></i>Jacobian', '<i class="shape-sq"></i>product E₁ × E₂');
  }
  const types = objs.map((v) => typeLabel(v?.type));
  const distinctTypes = [...new Set(types.filter(Boolean))];
  if (distinctTypes.length > 1) {
    enc.colors = types.map((t) => (t ? distinctTypes.indexOf(t) : null));
    distinctTypes.forEach((t, k) => enc.legend.push(`<i class="sw-dot vc${k % 6}"></i>type ${t}`));
  }
  // Grouping by A only means something if there are several A's; for
  // principal polarizations every vertex has A = E^g.
  const As = objs.map((v) => (v?.A != null ? String(v.A) : null));
  const distinctA = new Set(As.filter(Boolean));
  if (distinctA.size > 1 && distinctA.size < objs.length) {
    enc.groups = As;
    enc.legend.push('<i class="halo-sw"></i>same A');
  }
  return enc;
}

export function normalizeGraph(g) {
  if (!g) return null;
  const toMatrix = (lists) => lists.map((row) => {
    const out = new Array(lists.length).fill(0);
    for (const k of row) out[k]++;
    return out;
  });
  const matrix = Array.isArray(g.adjacency) ? toMatrix(g.adjacency) : null;
  const kinds = g.adjacency_by_kind ?? g.adjacency_by_ell ?? null;
  let matrixByEll = null, swapMatrix = null;
  if (kinds) {
    matrixByEll = {};
    for (const [k, lists] of Object.entries(kinds)) {
      if (k === "swap") swapMatrix = toMatrix(lists);
      else matrixByEll[k] = toMatrix(lists);
    }
    if (!Object.keys(matrixByEll).length) matrixByEll = null;
  }
  const vertices = g.vertices ?? [];
  const vertexLabels = vertices.map((v) => {
    const s = vertexLabel(v);
    return s.startsWith("j = ") ? s.slice(4) : s;
  });
  // Short labels for lists and the simulation: j for g = 1, (j₁, j₂) for
  // products, "Jac k" for Jacobians (full invariants are in the inspector).
  const vertexShort = vertices.map((v, i) => {
    if (Array.isArray(v) && v.length > 2) {
      // level structure: number the classes (E, C) over the same j
      let k = 0;
      for (let m = i - 1; m >= 0 && vertices[m][0] === v[0] && vertices[m][1] === v[1]; m--) k++;
      return `${fmtFp2(v)} · C${k + 1}`;
    }
    if (!v || typeof v !== "object" || Array.isArray(v)) return fmtFp2(v);
    if (v.label) return v.label;
    if (v.kind === "product" && Array.isArray(v.factors)) return `(${v.factors.map(fmtFp2).join(", ")})`;
    return `${v.kind === "jacobian" ? "Jac" : "v"} ${i}`;
  });
  const info = vertices.map((v, i) => vertexInfo(v, g.weights?.[i] ?? null));
  let spectrum = null;
  if (Array.isArray(g.eigenvalues)) spectrum = g.eigenvalues.map((x) => (Array.isArray(x) ? x : [x, 0]));
  else if (Array.isArray(g.spectrum)) spectrum = g.spectrum.map((x) => (Array.isArray(x) ? x : [x, 0]));
  let fieldLabel = "";
  if (typeof g.field === "string") fieldLabel = g.field;
  else if (g.field?.modulus_str) fieldLabel = `F_p² = F_p[t]/(${g.field.modulus_str})`;
  return { ...g, matrix, matrixByEll, swapMatrix, vertexLabels, vertexShort, vertexInfo: info,
           encoding: vertexEncoding(vertices), spectrum, fieldLabel };
}

export async function loadGraph(indexUrl, entry) {
  if (!entry.graph_file) return null;
  const res = await fetch(graphUrl(indexUrl, entry));
  if (!res.ok) throw new Error(`Could not load ${entry.graph_file} (${res.status})`);
  return normalizeGraph(await res.json());
}
