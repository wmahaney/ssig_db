# ssig_db data schema (version 2)

This is the contract between the generator (`ssig/`, `scripts/generate.py`) and
any consumer (the web frontend, notebooks). The machine-readable version of the
index entry is [`schema/entry.schema.json`](../schema/entry.schema.json).

## Layout

```
data/index.json                                      one metadata record per graph
data/graphs/d{dimension}/N{N}/p{p}/L{l1-l2-...}.json   the full graph
```

Graph ids are `d{dimension}.N{N}.p{p}.L{l1-l2-...}`, e.g. `d1.N1.p103.L2` or
`d1.N1.p103.L2-3`.

## Parameters (the filter axes)

| field | type | meaning |
|---|---|---|
| `dimension` | int | g, the dimension of the abelian varieties: 1 = elliptic curves, 2 = surfaces, ... Only g = 1 is populated so far. |
| `p` | int | the characteristic; vertices live over F_{p^2}. |
| `L` | int[] | the **set of isogeny degrees**, sorted, distinct primes ≠ p. The graph is the union of the ℓ-isogeny graphs for ℓ ∈ L, e.g. `[2]`, `[2,3]`, `[2,3,5]`, `[3,5]`. |
| `L_label` | string | `L` joined by commas, e.g. `"2,3"` (for display / exact-match filters). |
| `num_degrees` | int | \|L\| |
| `N` | int | the **level-structure modulus**: level structure is an orbit of a subgroup H ≤ GL₂(Z/NZ) acting on bases of E[N]. N = 1 means no level structure. Must be coprime to p and to every ℓ ∈ L. |
| `level_structure` | string | which H: `"none"` (N = 1), `"Gamma0"` (H = Borel: a cyclic subgroup of order N), `"Gamma1"` (a point of order N), `"full"` (H = 1: a basis of E[N]), `"H"` (other H, described in the graph file). `"none"` and `"Gamma0"` are implemented. |
| `polarization` | string | polarization type of the vertices. `"principal"` for every current entry (an elliptic curve has a unique principal polarization). See *Higher dimension* below. |
| `mu` | string or null | label of μ for μ-isogeny graphs (see below); null for ordinary ℓ- / (ℓ,…,ℓ)-isogenies. |
| `rm_disc` | int or null | discriminant of the totally real field F containing μ; null when μ is not used. |
| `mu_norm` | int or null | N_{F/Q}(μ); null when μ is not used. |

## `data/index.json`

```json
{"schema_version": 2, "generated": "<ISO-8601 UTC>", "count": 3632, "entries": [ {...}, ... ]}
```

One entry per graph. All fields are present on every entry; a value is `null`
where it is undefined (e.g. spectral data of a one-vertex graph).

| field | type | definition |
|---|---|---|
| `id` | string | see above |
| `dimension` … `mu_norm` | | parameters, see above |
| `num_vertices` | int | n = number of supersingular j-invariants (g = 1, N = 1); classes (E, C) for Γ₀(N) |
| `degree` | int | out-degree d = Σ_{ℓ∈L} (ℓ+1) (every row of A sums to d) |
| `num_directed_edges` | int | n·d = Σ A_{jj'}, counted with multiplicity |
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
| `lambda2` | float or null | λ(G) = max |λ| over the nontrivial eigenvalues (all eigenvalues except one copy of d) |
| `lambda_second` | float or null | second largest eigenvalue (signed) |
| `lambda_min` | float or null | smallest eigenvalue |
| `spectral_gap` | float or null | d − `lambda2` (two-sided gap) |
| `one_sided_gap` | float or null | d − `lambda_second` |
| `ramanujan_bound` | float | 2√(d−1), the Ramanujan bound for a d-regular graph (= 2√ℓ when L = {ℓ}) |
| `is_ramanujan` | bool | `lambda2` ≤ 2√(d−1). Always true when \|L\| = 1 (Pizer); often **false** when \|L\| ≥ 2 |
| `hecke_bound` | float | Σ_{ℓ∈L} 2√ℓ, the bound Deligne's theorem gives for A_L |
| `within_hecke_bound` | bool | `lambda2` ≤ `hecke_bound` (always true; stored as a check) |
| `p_mod_12` | int | p mod 12 (determines whether j = 0, 1728 occur) |
| `charpoly_factor_degrees` | int[] | degrees of the irreducible factors of det(x − A) over Z, with multiplicity, ascending |
| `graph_file` | string | path, relative to the repository root, of the full graph file |

Floats are rounded to 10 decimal places.

## Graph files

```json
{
  "schema_version": 2, "id": "d1.N1.p37.L2", "dimension": 1, "p": 37,
  "L": [2], "L_label": "2", "num_degrees": 1, "N": 1, "level_structure": "none",
  "polarization": "principal", "mu": null, "rm_disc": null, "mu_norm": null,
  "field": {"p": 37, "degree": 2, "generator": "t", "modulus": [35, 0, 1], "modulus_str": "t^2 + 35"},
  "vertex_encoding": "j = a + b*t, stored as [a, b]",
  "vertices": [[8, 0], [3, 10], [3, 27]],
  "weights": [1, 1, 1],
  "adjacency": [[0, 1, 2], [0, 1, 1], ...],
  "adjacency_by_ell": {"2": [[0, 1, 2], [0, 1, 1], ...]},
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
* **`adjacency`.** `adjacency[i]` is the sorted list of the d out-neighbours of
  vertex i, *with repetition*: A_{ik} = number of occurrences of k. For L = {ℓ},
  A_{jj'} is the multiplicity of j' as a root of Φ_ℓ(j, Y) (see `docs/MATH.md`);
  in general A_L = Σ_{ℓ∈L} A_ℓ. A is not symmetric in general; it satisfies
  w_{j'} A_{jj'} = w_j A_{j'j}.
* **`adjacency_by_ell`.** The same format for each ℓ ∈ L separately (keys are
  ℓ as strings), e.g. to colour edges by degree.
* **`weights`.** w_j = #Aut(E_j)/2: 3 for j = 0, 2 for j = 1728, 1 otherwise
  (p > 3); 12 for p = 2 and 6 for p = 3.
* **`eigenvalues`.** The spectrum of A_L, real, descending.
* **`charpoly_factors`.** The exact factorisation of det(x − A) over Z, with
  integer coefficients as decimal strings (low degree first). Stored only when
  n ≤ 60 (the coefficients get long), otherwise `null`; the degrees are always in
  the index.

## Versioning

Adding a field is backwards compatible and does not bump `schema_version`.
Renaming or changing the meaning of a field does.

## Current contents

* L = {ℓ} for ℓ ∈ {2, 3, 5, 7, 11, 13}, every prime p < 2000.
* every L ⊆ {2, 3, 5, 7} with \|L\| ≥ 2 (11 sets), every prime p < 1000.

## Level structure Γ₀(N)

`level_structure = "Gamma0"`, N ≥ 2 coprime to p and to every ℓ ∈ L, p ≥ 5; ids are
`d1.N{N}.p{p}.L{...}` (an id with N > 1 means Γ₀(N); other structures will need a
suffix when they are added). Mathematics and checks: `docs/MATH.md`.

* **Vertices** are pairs (E, C), C ⊂ E[N] *cyclic* of order N, up to isomorphism;
  an ℓ-isogeny φ maps (E, C) to (E/ker φ, φ(C)) [Arpin 2024].
* **`vertices`** (graph files) and pack labels: `[a, b, c₀, c₁, …]`. j(E) = a + b·t.
  The rest describes C on the fixed model of E (y² = x³ + 1 for j = 0,
  y² = x³ + x for j = 1728, else y² = x³ + 3j(1728−j)x + 2j(1728−j)²): for each
  prime power q^e ‖ N, in increasing order of q, the non-leading coefficients
  (low degree first, each a pair u, v meaning u + v·t) of the kernel polynomial
  ∏(x − x(P)) of the q-primary part of C, of degree ⌊q^e/2⌋. C is the
  representative of its Aut(E)-orbit with the smallest such list. Vertices are
  sorted by (b, a), then by the list. Graph files carry
  `"level": {"N", "structure", "prime_powers", "label_degrees", "model"}`.
* **`weights`** are w_v = #Aut(E, C)/2, and `mass` = Σ 1/w_v = (p−1)ψ(N)/12 with
  ψ(N) = N∏_{q|N}(1 + 1/q).
* **`num_vertices`** = 1 + dim S₂(Γ₀(pN))^{p-new}; `degree`, the adjacency format
  and the relation w_{v'}A_{vv'} = w_v A_{v'v} are as for N = 1.
* `num_fp_vertices`, `has_j0`, `has_j1728`, `p_mod_12` refer to j(E) only.

Not populated yet: `"Gamma1"`, `"full"`, `"H"`. In general a level-H structure is
an H-orbit of isomorphisms (Z/NZ)² → E[N], for H ≤ GL₂(Z/NZ); "full" is H = 1.

## Higher dimension: polarizations and μ, proposed design

This part is a proposal; nothing is generated yet.

1. **Why polarizations are the vertices.** For g ≥ 2 every superspecial abelian
   variety over F̄_p is isomorphic to E^g, for any supersingular E (Deligne;
   Shioda 1979; Ogus). So the unpolarized "graph" has one vertex, and the
   information sits in the polarizations: principal polarizations on E^g up to
   automorphism correspond to isometry classes of positive definite unimodular
   Hermitian lattices of rank g over a maximal order O of B_{p,∞}
   [Ibukiyama–Katsura–Oort 1986]. A vertex is therefore a pair (A, λ).
2. **Polarization type.** `polarization` (index) is `"principal"` or a type
   `"(1,d_2,…,d_g)"` with d_i | d_{i+1}.
   *Caveat:* for principally polarized superspecial varieties the underlying A is
   always E^g, so "same A, different λ" does not separate vertices: every vertex
   is a polarization swap of every other. Swapping becomes a non-trivial relation
   only between different polarization *types*, with RM data (item 5), or for
   supersingular but non-superspecial varieties (g ≥ 3).

2a. **Per-vertex polarization data (graph files, g ≥ 2).** Each vertex becomes an
   object, so the pair (A, λ) can be displayed:

   ```json
   {"A": "E^2",
    "label": "v3",                           // optional canonical display name
    "kind": "jacobian",                      // or "product" (decomposable)
    "hermitian": [["1","0"],["0","1"]],      // H in M_g(O), entries in a fixed Z-basis of O
    "type": [1, 1],                          // polarization type (d_1,...,d_g)
    "invariants": {"igusa_clebsch": [[a,b],[a,b],[a,b],[a,b]]},  // jacobian: in F_{p^2}
    "factors": null,                         // product: [[a,b],[a,b]], the two j-invariants
    "aut_order": 2,
    "polarization_class": 0}                 // index among λ on the same A (item 5)
   ```

   `hermitian` is the positive definite Hermitian matrix H with det H = 1
   attached to λ on E^g (λ ↔ H up to H ↦ U*HU, U ∈ GL_g(O)), stored in reduced
   form [Ibukiyama–Katsura–Oort 1986]. `kind` says whether (A, λ) is the Jacobian of a
   genus-2 curve or a product E₁ × E₂ with the product polarization; for g = 2 every
   principally polarized superspecial surface is one of the two [Ibukiyama–Katsura–Oort 1986].
   For g = 1, vertices stay `[a, b]` (λ is unique).
3. **(ℓ,…,ℓ)-isogenies.** An edge (A, λ) → (B, λ_B) is an isogeny φ with
   φ*λ_B = ℓλ, i.e. ker φ is a maximal isotropic subgroup of A[ℓ] for the
   λ-Weil pairing. Their number, and so `degree` for L = {ℓ}, is
   Π_{i=1}^{g}(ℓ^i + 1): (ℓ+1)(ℓ²+1) for surfaces [Castryck–Decru–Smith 2020 for g = 2].
4. **μ-isogenies.** When A has real multiplication by the maximal order O_F of a
   totally real field F of degree g, take μ ∈ O_F totally positive; a μ-isogeny
   satisfies φ*λ_B = λ∘μ, with kernel an O_F-stable maximal isotropic subgroup of
   A[μ]. μ = ℓ ∈ Z recovers item 3. The index stores `mu` (a label such as
   `"2+sqrt5"`, written in the integral basis of O_F), `rm_disc` (disc F) and
   `mu_norm` (N_{F/Q}(μ)).
5. **How swapping μ and swapping polarizations interact.** Replacing λ by λ∘u for
   a totally positive unit u turns μ-isogenies into (μu^{-1})-isogenies. If
   u = ε² is a square, (A, λ) ≅ (A, λ∘u) via ε, so μ only matters modulo squares of
   units; otherwise u changes the polarization class. Proposal: store μ reduced
   modulo O_F^{×2} (a canonical representative), and record the polarization
   class in O_F^{×,+}/O_F^{×2} per vertex, so a "μ-swap" and a polarization swap
   are the same operation seen from the two sides, and the database contains
   each graph once.
