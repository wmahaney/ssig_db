// Pure filtering / sorting logic (no DOM), so it can be unit-tested in Node.

// Parse a numeric filter expression into a predicate.
// Grammar: comma-separated terms; each term is one of
//   7        exact value
//   5-100    inclusive range   (also 5..100)
//   >50 >=50 <50 <=50
//   none     matches null (e.g. no level L)
// Returns { ok, test, error }. Empty input matches everything.
export function parseNumericFilter(text) {
  const src = String(text ?? "").trim();
  if (!src) return { ok: true, test: () => true, empty: true };
  const tests = [];
  for (const rawTerm of src.split(/[,\s]+/).filter(Boolean)) {
    const t = rawTerm.trim();
    let m;
    if (/^(none|null|-)$/i.test(t)) tests.push((v) => v == null);
    else if ((m = t.match(/^(-?\d+(?:\.\d+)?)$/))) { const a = +m[1]; tests.push((v) => v === a); }
    else if ((m = t.match(/^(-?\d+(?:\.\d+)?)(?:-|\.\.)(-?\d+(?:\.\d+)?)$/))) {
      const a = +m[1], b = +m[2]; tests.push((v) => v != null && v >= a && v <= b);
    } else if ((m = t.match(/^(>=|<=|>|<)(-?\d+(?:\.\d+)?)$/))) {
      const a = +m[2];
      const op = { ">": (v) => v > a, ">=": (v) => v >= a, "<": (v) => v < a, "<=": (v) => v <= a }[m[1]];
      tests.push((v) => v != null && op(v));
    } else return { ok: false, test: () => true, error: `Can't read “${t}”. Try 7, 5-100, >50 or none.` };
  }
  return { ok: true, test: (v) => tests.some((f) => f(v)) };
}

// Set-valued fields (e.g. L = {2, 3}, the set of isogeny degrees).
// text is a list of numbers; mode says how the entry's set must relate to it:
//   exact    entry set == given set
//   contains entry set ⊇ given set   (e.g. "graphs using 2-isogenies")
//   within   entry set ⊆ given set   (e.g. "only degrees from {2,3,5}")
//   any      entry set ∩ given set ≠ ∅
export const SET_MODES = ["exact", "contains", "within", "any"];
export function parseSetFilter(text, mode = "exact") {
  const src = String(text ?? "").replace(/[{}\[\]]/g, " ").trim();
  if (!src) return { ok: true, test: () => true, empty: true };
  const want = [];
  for (const t of src.split(/[,\s]+/).filter(Boolean)) {
    if (!/^-?\d+$/.test(t)) return { ok: false, test: () => true, error: `Can't read “${t}”. Use a list like 2,3.` };
    want.push(Number(t));
  }
  const W = new Set(want);
  const asSet = (v) => new Set(Array.isArray(v) ? v : v == null ? [] : [v]);
  const tests = {
    exact: (v) => { const S = asSet(v); return S.size === W.size && [...W].every((x) => S.has(x)); },
    contains: (v) => { const S = asSet(v); return [...W].every((x) => S.has(x)); },
    within: (v) => { const S = asSet(v); return S.size > 0 && [...S].every((x) => W.has(x)); },
    any: (v) => { const S = asSet(v); return [...W].some((x) => S.has(x)); },
  };
  if (!tests[mode]) return { ok: false, test: () => true, error: `Unknown mode ${mode}` };
  return { ok: true, test: tests[mode] };
}

export function isPrime(n) {
  if (!Number.isInteger(n) || n < 2) return false;
  for (let d = 2; d * d <= n; d++) if (n % d === 0) return false;
  return true;
}

// state = { numeric: {field: text}, sets: {field: Set|array of allowed values},
//           setFilters: {field: {text, mode}},
//           bools: {field: "any"|"yes"|"no"}, search: text }
export function buildPredicate(state) {
  const preds = [];
  const errors = {};
  for (const [field, text] of Object.entries(state.numeric ?? {})) {
    const r = parseNumericFilter(text);
    if (!r.ok) errors[field] = r.error;
    else if (!r.empty) preds.push((e) => r.test(e[field]));
  }
  for (const [field, f] of Object.entries(state.setFilters ?? {})) {
    const r = parseSetFilter(f.text, f.mode);
    if (!r.ok) errors[field] = r.error;
    else if (!r.empty) preds.push((e) => r.test(e[field]));
  }
  for (const [field, allowed] of Object.entries(state.sets ?? {})) {
    const s = allowed instanceof Set ? allowed : new Set(allowed);
    if (s.size) preds.push((e) => s.has(e[field]));
  }
  for (const [field, val] of Object.entries(state.bools ?? {})) {
    if (val === "yes") preds.push((e) => e[field] === true);
    if (val === "no") preds.push((e) => e[field] === false);
  }
  const q = (state.search ?? "").trim().toLowerCase();
  if (q) preds.push((e) => String(e.id).toLowerCase().includes(q));
  return { test: (e) => preds.every((f) => f(e)), errors };
}

export function sortEntries(entries, key, dir = 1) {
  const cmp = (a, b) => {
    const x = a[key], y = b[key];
    if (x == null && y == null) return 0;
    if (x == null) return 1;   // nulls last regardless of direction
    if (y == null) return -1;
    if (typeof x === "number" && typeof y === "number") return (x - y) * dir;
    return String(x).localeCompare(String(y), undefined, { numeric: true }) * dir;
  };
  const lkey = (e) => (Array.isArray(e.L) ? e.L.join(",") : String(e.L ?? ""));
  return [...entries].sort((a, b) => cmp(a, b) || (a.p - b.p) ||
    lkey(a).localeCompare(lkey(b), undefined, { numeric: true }));
}

// URL query <-> filter state, so filtered views can be shared as links.
export function stateToQuery(state) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(state.numeric ?? {})) if (String(v).trim()) q.set(k, v);
  for (const [k, v] of Object.entries(state.sets ?? {})) { const a = [...v]; if (a.length) q.set(k, a.join("|")); }
  for (const [k, v] of Object.entries(state.bools ?? {})) if (v && v !== "any") q.set(k, v);
  for (const [k, v] of Object.entries(state.setFilters ?? {})) {
    if (!String(v.text ?? "").trim()) continue;
    q.set(k, v.text);
    if (v.mode && v.mode !== "exact") q.set(`${k}_mode`, v.mode);
  }
  if (state.search) q.set("q", state.search);
  if (state.sort) q.set("sort", `${state.sort.dir < 0 ? "-" : ""}${state.sort.key}`);
  return q.toString();
}

export function queryToState(query, fields) {
  const q = new URLSearchParams(query);
  const state = { numeric: {}, sets: {}, setFilters: {}, bools: {}, search: q.get("q") ?? "", sort: null };
  for (const f of fields) {
    const v = q.get(f.key);
    if (v == null) continue;
    if (f.type === "bool") state.bools[f.key] = v;
    else if (f.type === "set") state.setFilters[f.key] = { text: v, mode: q.get(`${f.key}_mode`) ?? "exact" };
    else if (f.type === "category" || f.key === "dimension")
      state.sets[f.key] = new Set(v.split("|").map((x) => (f.type === "category" ? x : Number(x))));
    else if (f.type === "int" || f.type === "float") state.numeric[f.key] = v;
  }
  const s = q.get("sort");
  if (s) state.sort = { key: s.replace(/^-/, ""), dir: s.startsWith("-") ? -1 : 1 };
  return state;
}

export function toCSV(entries, fields) {
  const esc = (v) => {
    if (v == null) return "";
    const s = Array.isArray(v) ? `{${v.join(";")}}` : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [fields.map((f) => f.key).join(","),
          ...entries.map((e) => fields.map((f) => esc(e[f.key])).join(","))].join("\n");
}
