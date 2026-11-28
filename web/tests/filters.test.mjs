import { test } from "node:test";
import assert from "node:assert/strict";
import { parseNumericFilter, parseSetFilter, buildPredicate, sortEntries, stateToQuery, queryToState, toCSV } from "../js/filters.js";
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
  { id: "a", dimension: 1, p: 11, L: [2], N: 1, level_structure: "none", is_ramanujan: true },
  { id: "b", dimension: 1, p: 13, L: [3], N: 1, level_structure: "none", is_ramanujan: true },
  { id: "c", dimension: 2, p: 11, L: [2, 3], N: 3, level_structure: "Gamma0", is_ramanujan: false },
];

test("set filter modes for L", () => {
  const ids = (text, mode) => E.filter((e) => parseSetFilter(text, mode).test(e.L)).map((e) => e.id);
  assert.deepEqual(ids("2", "exact"), ["a"]);
  assert.deepEqual(ids("{3, 2}", "exact"), ["c"]);
  assert.deepEqual(ids("2", "contains"), ["a", "c"]);
  assert.deepEqual(ids("2,5", "within"), ["a"]);
  assert.deepEqual(ids("2,3", "within"), ["a", "b", "c"]);
  assert.deepEqual(ids("3,7", "any"), ["b", "c"]);
  assert.deepEqual(ids("", "exact"), ["a", "b", "c"]);
  assert.equal(parseSetFilter("x").ok, false);
});

test("predicate combines filters", () => {
  const ids = (st) => E.filter(buildPredicate(st).test).map((e) => e.id);
  assert.deepEqual(ids({ numeric: { p: "11" } }), ["a", "c"]);
  assert.deepEqual(ids({ numeric: { p: "11" }, sets: { dimension: new Set([2]) } }), ["c"]);
  assert.deepEqual(ids({ sets: { level_structure: ["none"] }, setFilters: { L: { text: "3", mode: "contains" } } }), ["b"]);
  assert.deepEqual(ids({ numeric: { N: ">1" } }), ["c"]);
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
               setFilters: { L: { text: "2,3", mode: "within" } },
               bools: { is_ramanujan: "yes" }, search: "g1", sort: { key: "p", dir: -1 } };
  const back = queryToState(stateToQuery(st), fields);
  assert.equal(back.numeric.p, "5-100");
  assert.deepEqual([...back.sets.dimension], [1, 2]);
  assert.deepEqual([...back.sets.level_structure], ["Gamma0"]);
  assert.equal(back.bools.is_ramanujan, "yes");
  assert.equal(back.search, "g1");
  assert.deepEqual(back.sort, { key: "p", dir: -1 });
  assert.deepEqual(back.setFilters.L, { text: "2,3", mode: "within" });
});

test("normalize: v1 (ell + L=level) becomes v2 (L set + N)", () => {
  const e = normalizeEntry({ l: 2, p: 7, L: 1, lambda2: 1, degree: 3 });
  assert.deepEqual(e.L, [2]); assert.equal(e.N, 1); assert.ok(!("ell" in e));
  assert.equal(e.dimension, 1); assert.equal(e.level_structure, "none");
  assert.equal(e.polarization, "principal"); assert.equal(e.spectral_gap, 2);
  const v2 = normalizeEntry({ p: 7, L: [3, 2], N: 5, level_structure: "Gamma0" });
  assert.deepEqual(v2.L, [2, 3]); assert.equal(v2.N, 5);
});

test("L is described as a set field", () => {
  const f = describeFields(E.map(normalizeEntry));
  assert.equal(f.find((x) => x.key === "L").type, "set");
});

test("unknown fields become columns; number lists are sets; objects skipped", () => {
  const f = describeFields([normalizeEntry({ p: 5, ell: 2, foo: 1.5, degs: [1, 2], obj: { a: 1 } })]);
  assert.ok(f.some((x) => x.key === "foo" && x.type === "float"));
  assert.ok(f.some((x) => x.key === "degs" && x.type === "set"));
  assert.ok(!f.some((x) => x.key === "obj"));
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
  const g2 = normalizeGraph({ adjacency: [[0, 1]], adjacency_by_ell: { 2: [[0, 0, 0]], 3: [[0, 0, 0, 0]] } });
  assert.deepEqual(g2.matrixByEll, { 2: [[3]], 3: [[4]] });
});

import { vertexEncoding, vertexInfo, vertexLabel } from "../js/data.js";
test("(A, λ) vertex encoding", () => {
  const V = [
    { A: "A1", kind: "jacobian", type: [1, 1], hermitian: [["1", "0"], ["0", "1"]], invariants: { igusa_clebsch: [[1, 0], [2, 0], [3, 1], [4, 0]] } },
    { A: "A1", kind: "product", type: [1, 2], factors: [[1, 0], [2, 3]] },
    { A: "A2", kind: "jacobian", type: [1, 1] },
  ];
  const enc = vertexEncoding(V);
  assert.deepEqual(enc.shapes, ["circle", "square", "circle"]);
  assert.deepEqual(enc.colors, [0, 1, 0]);
  assert.deepEqual(enc.groups, ["A1", "A1", "A2"]);
  // principal case: every vertex on the same A → no grouping, one type → no colours
  const P = vertexEncoding([{ A: "E^2", kind: "jacobian", type: [1, 1] }, { A: "E^2", kind: "jacobian", type: [1, 1] }]);
  assert.equal(P.groups, undefined); assert.equal(P.colors, undefined); assert.equal(P.shapes, undefined);
  assert.deepEqual(vertexEncoding([[1, 0], [2, 3]]), {});
  assert.match(vertexLabel(V[1]), /\(1, 2 \+ 3t\)/);
  assert.match(vertexLabel(V[0]), /IC = \(1 : 2 : 3 \+ t : 4\)/);
  const info = Object.fromEntries(vertexInfo(V[0]));
  assert.deepEqual(info["Hermitian form H"], { matrix: [["1", "0"], ["0", "1"]] });
  assert.equal(info["Polarization type"], "(1,1)");
  assert.deepEqual(vertexInfo([5, 0], 2), [["j", "5"], ["j ∈ F_p", "yes"], ["#Aut(E)/2", "2"]]);
});
