import { test } from "node:test";
import assert from "node:assert/strict";
import { parseNumericFilter, buildPredicate, sortEntries, stateToQuery, queryToState, toCSV } from "../js/filters.js";
import { normalizeEntry, describeFields } from "../js/data.js";

test("numeric filter grammar", () => {
  const t = (s, v) => parseNumericFilter(s).test(v);
  assert.ok(t("", 5));
  assert.ok(t("7", 7) && !t("7", 8));
  assert.ok(t("5-100", 5) && t("5-100", 100) && !t("5-100", 101));
  assert.ok(t("5..10", 7));
  assert.ok(t(">50", 51) && !t(">50", 50) && t(">=50", 50));
  assert.ok(t("<3", 2) && !t("<3", 3) && t("<=3", 3));
  assert.ok(t("2,3,5", 3) && !t("2,3,5", 4));
  assert.ok(t("2 3", 3));
  assert.ok(t("none", null) && !t("none", 3) && !t(">1", null));
  assert.equal(parseNumericFilter("abc").ok, false);
});

const E = [
  { id: "a", dimension: 1, p: 11, ell: 2, L: 1, level_structure: "none", is_ramanujan: true },
  { id: "b", dimension: 1, p: 13, ell: 3, L: 1, level_structure: "none", is_ramanujan: true },
  { id: "c", dimension: 2, p: 11, ell: 2, L: 3, level_structure: "Gamma0", is_ramanujan: false },
];

test("predicate combines filters", () => {
  const ids = (st) => E.filter(buildPredicate(st).test).map((e) => e.id);
  assert.deepEqual(ids({ numeric: { p: "11" } }), ["a", "c"]);
  assert.deepEqual(ids({ numeric: { p: "11" }, sets: { dimension: new Set([2]) } }), ["c"]);
  assert.deepEqual(ids({ sets: { level_structure: ["none"] }, numeric: { ell: "3" } }), ["b"]);
  assert.deepEqual(ids({ bools: { is_ramanujan: "no" } }), ["c"]);
  assert.deepEqual(ids({ search: "B" }), ["b"]);
  assert.ok("p" in buildPredicate({ numeric: { p: "x" } }).errors);
});

test("sort puts nulls last", () => {
  const rows = [{ p: 3, x: null }, { p: 1, x: 2 }, { p: 2, x: 1 }];
  assert.deepEqual(sortEntries(rows, "x", 1).map((r) => r.x), [1, 2, null]);
  assert.deepEqual(sortEntries(rows, "x", -1).map((r) => r.x), [2, 1, null]);
});

test("URL state round-trips", () => {
  const fields = describeFields(E.map(normalizeEntry));
  const st = { numeric: { p: "5-100" }, sets: { dimension: new Set([1, 2]), level_structure: new Set(["Gamma0"]) },
               bools: { is_ramanujan: "yes" }, search: "g1", sort: { key: "p", dir: -1 } };
  const back = queryToState(stateToQuery(st), fields);
  assert.equal(back.numeric.p, "5-100");
  assert.deepEqual([...back.sets.dimension], [1, 2]);
  assert.deepEqual([...back.sets.level_structure], ["Gamma0"]);
  assert.equal(back.bools.is_ramanujan, "yes");
  assert.equal(back.search, "g1");
  assert.deepEqual(back.sort, { key: "p", dir: -1 });
});

test("normalize aliases and defaults", () => {
  const e = normalizeEntry({ l: 2, p: 7, lambda2: 1, degree: 3 });
  assert.equal(e.ell, 2); assert.equal(e.dimension, 1); assert.equal(e.level_structure, "none");
  assert.equal(e.L, 1); assert.equal(e.spectral_gap, 2);
});

test("unknown fields become columns, lists are skipped", () => {
  const f = describeFields([normalizeEntry({ p: 5, ell: 2, foo: 1.5, degs: [1, 2] })]);
  assert.ok(f.some((x) => x.key === "foo" && x.type === "float"));
  assert.ok(!f.some((x) => x.key === "degs"));
});

test("CSV escaping", () => {
  assert.equal(toCSV([{ a: 'x,"y"', b: null }], [{ key: "a" }, { key: "b" }]), 'a,b\n"x,""y""",');
});

import { normalizeGraph } from "../js/data.js";
test("graph file: neighbour lists, real eigenvalues, [a,b] vertices", () => {
  const g = normalizeGraph({ adjacency: [[0, 0, 1], [0, 1, 1]], eigenvalues: [3, -1],
                             vertices: [[0, 0], [5, 2]], field: { modulus_str: "t^2 - 2" } });
  assert.deepEqual(g.matrix, [[2, 1], [1, 2]]);
  assert.deepEqual(g.spectrum, [[3, 0], [-1, 0]]);
  assert.deepEqual(g.vertexLabels, ["0", "5 + 2t"]);
  assert.match(g.fieldLabel, /t\^2 - 2/);
});
