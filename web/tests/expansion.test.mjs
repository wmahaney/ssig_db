import { test } from "node:test";
import assert from "node:assert/strict";
import { bfsDistances, ballGrowth, stationary, walkSimulation, mixingTime, totalVariation } from "../js/expansion.js";

// Complete graph K4 (3-regular): one step reaches everything.
const K4 = [[0, 1, 1, 1], [1, 0, 1, 1], [1, 1, 0, 1], [1, 1, 1, 0]];
// A small non-symmetric but reversible 3-regular multigraph (like j = 1728):
// w = (1, 3): w0*A01 = 1*3 = 3 = w1*A10 = 3*1.
const R = [[0, 3], [1, 2]];

test("BFS and ball growth on K4", () => {
  assert.deepEqual(bfsDistances(K4, 0), [0, 1, 1, 1]);
  const g = ballGrowth(K4, 0);
  assert.deepEqual(g.rows.map((r) => r.ball), [1, 4]);
  assert.equal(g.rows[0].sphere, 3);
  assert.equal(g.rows[0].edgeBoundary, 3);
  assert.deepEqual(g.rows.map((r) => r.treeBound), [1, 4]);
});

test("stationary distribution of a reversible non-symmetric walk", () => {
  const { pi, reversible } = stationary(R);
  assert.ok(reversible);
  assert.ok(Math.abs(pi[0] - 0.25) < 1e-12 && Math.abs(pi[1] - 0.75) < 1e-12);
});

test("walk converges and respects the spectral bound", () => {
  // Eigenvalues of R: 3 and -1, so λ₂ = 1.
  const sim = walkSimulation(R, 0, 30, 1);
  for (let t = 0; t <= 30; t++) assert.ok(sim.tv[t] <= sim.bound[t] + 1e-12, `t=${t}`);
  assert.ok(sim.tv[30] < 1e-12);
  assert.equal(mixingTime(sim.tv, 0.25), 1);
  assert.equal(totalVariation([1, 0], [0, 1]), 1);
});
