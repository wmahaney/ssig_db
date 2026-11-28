# ssig_db data schema (version 1)

This is the contract between the generator (`ssig/`, `scripts/generate.py`) and
any consumer (the web frontend, notebooks). The machine-readable version of the
index entry is [`schema/entry.schema.json`](../schema/entry.schema.json).

## Layout

```
data/index.json                                   one metadata record per graph
data/graphs/d{dimension}/N{L}/p{p}/l{ell}.json    the full graph
```

Graph ids are `d{dimension}.N{L}.p{p}.l{ell}`, e.g. `d1.N1.p103.l2`.

## Parameters (the filter axes)

| field | meaning |
|---|---|
| `dimension` | g, the dimension of the principally polarised abelian varieties: 1 = elliptic curves, 2 = surfaces, ... Only g = 1 is populated so far. |
| `p` | the characteristic; vertices live over F_{p^2}. |
| `ell` | the prime isogeny degree ℓ (ℓ ≠ p). For g ≥ 2 this will mean (ℓ,…,ℓ)-isogenies. |
| `L` | the level N of the level structure. `L = 1` means no level structure. |
| `level_structure` | `"none"` (L = 1), reserved: `"Gamma0"`, `"Gamma1"`, `"full"` (Γ₀(N), Γ₁(N), Γ(N)). |

## `data/index.json`

```json
{"schema_version": 1, "generated": "<ISO-8601 UTC>", "count": 1812, "entries": [ {...}, ... ]}
```

One entry per graph. All fields are present on every entry; a value is `null`
where it is undefined (e.g. spectral data of a one-vertex graph).

| field | type | definition |
|---|---|---|
| `id` | string | see above |
| `dimension`, `p`, `ell`, `L`, `level_structure` | | parameters, see above |
| `num_vertices` | int | n = number of supersingular j-invariants (g = 1) |
| `degree` | int | out-degree ℓ+1 (every row of A sums to ℓ+1) |
| `num_directed_edges` | int | n(ℓ+1) = Σ A_{jj'}, counted with multiplicity |
| `num_edges` | int | edges of the underlying simple graph: unordered pairs {j ≠ j'} with A_{jj'} > 0 |
| `num_loops` | int | trace(A): loops counted with multiplicity |
| `num_loop_vertices` | int | vertices with at least one loop |
| `num_multi_edges` | int | unordered pairs {j ≠ j'} with A_{jj'} ≥ 2 or A_{j'j} ≥ 2 |
| `is_simple` | bool | no loops and no multi-edges |
| `num_fp_vertices` | int | vertices with j ∈ F_p (the "spine") |
| `has_j0`, `has_j1728` | bool | whether j = 0, j = 1728 are supersingular |
| `mass` | float | Σ_j 1/w_j with w_j = #Aut(E_j)/2. Equals (p−1)/12 (Eichler mass formula) |
| `diameter` | int | diameter of the underlying undirected graph |
| `girth` | int or null | girth of the underlying *simple* graph (loops and multi-edges ignored); null if it is a forest |
| `lambda2` | float or null | λ(G) = max |λ| over the nontrivial eigenvalues (all eigenvalues except one copy of ℓ+1) |
| `lambda_second` | float or null | second largest eigenvalue (signed) |
| `lambda_min` | float or null | smallest eigenvalue |
| `spectral_gap` | float or null | (ℓ+1) − `lambda2` (two-sided gap) |
| `one_sided_gap` | float or null | (ℓ+1) − `lambda_second` |
| `ramanujan_bound` | float | 2√ℓ |
| `is_ramanujan` | bool | `lambda2` ≤ 2√ℓ (always true for g = 1, by Pizer's theorem; stored as a check) |
| `p_mod_12` | int | p mod 12 (determines whether j = 0, 1728 occur) |
| `charpoly_factor_degrees` | int[] | degrees of the irreducible factors of det(x − A) over Z, with multiplicity, ascending |
| `graph_file` | string | path, relative to the repository root, of the full graph file |

Floats are rounded to 10 decimal places.

## Graph files

```json
{
  "schema_version": 1, "id": "d1.N1.p37.l2", "dimension": 1, "p": 37, "ell": 2, "L": 1,
  "level_structure": "none",
  "field": {"p": 37, "degree": 2, "generator": "t", "modulus": [35, 0, 1], "modulus_str": "t^2 + 35"},
  "vertex_encoding": "j = a + b*t, stored as [a, b]",
  "vertices": [[8, 0], [3, 10], [3, 27]],
  "weights": [1, 1, 1],
  "adjacency": [[0, 1, 2], [0, 1, 1], ...],
  "eigenvalues": [3.0, 0.0, -2.0],
  "charpoly_factors": [{"coeffs": ["-3", "1"], "multiplicity": 1}, ...]
}
```

* **Field model.** F_{p^2} = F_p[t]/(f), with `modulus` the coefficients of f,
  low degree first. f = t²+t+1 for p = 2; t²+1 for p ≡ 3 (mod 4); otherwise
  t² − n with n the least positive quadratic non-residue mod p.
* **`vertices`.** j = a + b·t is stored as `[a, b]` with 0 ≤ a, b < p. Vertices
  are sorted by (b, a), so the F_p-vertices (b = 0) come first, in increasing order.
  Galois conjugation (Frobenius) is j ↦ j^p.
* **`adjacency`.** `adjacency[i]` is the sorted list of the ℓ+1 out-neighbours of
  vertex i, *with repetition*: A_{ik} = number of occurrences of k. Here
  A_{jj'} is the multiplicity of j' as a root of Φ_ℓ(j, Y) (see `docs/MATH.md`).
  A is not symmetric in general; it satisfies w_{j'} A_{jj'} = w_j A_{j'j}.
* **`weights`.** w_j = #Aut(E_j)/2: 3 for j = 0, 2 for j = 1728, 1 otherwise
  (p > 3); 12 for p = 2 and 6 for p = 3.
* **`eigenvalues`.** The spectrum of A, real, descending.
* **`charpoly_factors`.** The exact factorisation of det(x − A) over Z, with
  integer coefficients as decimal strings (low degree first). Stored only when
  n ≤ 60 (the coefficients get long), otherwise `null`; the degrees are always in
  the index.

## Versioning

Adding a field is backwards compatible and does not bump `schema_version`.
Renaming or changing the meaning of a field does.

## Planned extensions (not yet populated)

* `level_structure = "Gamma0"`, `L = N`: vertices are pairs (E, C) with C ⊂ E
  cyclic of order N (Arpin 2022). Vertices will gain a second component.
* `dimension = 2`: superspecial principally polarised abelian surfaces with
  (ℓ,ℓ)-isogenies; vertices will be labelled by Igusa–Clebsch invariants
  (Jacobians) or pairs of j-invariants (products E × E'), and `degree` will be
  the number of maximal isotropic subgroups of A[ℓ], (ℓ+1)(ℓ²+1).
