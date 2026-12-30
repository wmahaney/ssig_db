# Mathematical background and correctness checks

## The graphs

Fix primes p and ℓ ≠ p. The supersingular ℓ-isogeny graph G(p, ℓ) has as
vertices the F̄_p-isomorphism classes of supersingular elliptic curves, i.e. their
j-invariants, which all lie in F_{p²} [Silverman, *AEC*, Thm V.3.1]. There are

$$ n = \left\lfloor \tfrac{p}{12} \right\rfloor + \begin{cases} 0 & p \equiv 1 \\ 1 & p \equiv 5, 7 \\ 2 & p\equiv 11 \end{cases} \pmod{12} $$

of them for p > 3, and one for p = 2, 3 [*AEC*, Thm V.4.1(c)].

The adjacency matrix is

$$ A_{jj'} = \#\{ C \subset E_j[\ell] \text{ cyclic of order } \ell : j(E_j/C) = j' \}
         = \operatorname{mult}_{Y=j'} \Phi_\ell(j, Y), $$

where Φ_ℓ is the classical modular polynomial [Cox, *Primes of the form x²+ny²*,
§11.C]. Each row sums to ℓ+1. A coincides with the Brandt matrix B(ℓ) attached to
a maximal order of the quaternion algebra B_{p,∞} [Gross, *Heights and the special
values of L-series*, 1987, §§1–2]. With w_j = #Aut(E_j)/2 one has
w_{j'}A_{jj'} = w_j A_{j'j} [Gross 1987, §1], so A is self-adjoint for the
inner product with weights 1/w_j, and its spectrum is real.

### Several degrees at once

For a set L of primes, G(p, L) has adjacency A_L = Σ_{ℓ∈L} A_ℓ and degree
d = Σ_{ℓ∈L}(ℓ+1). The Brandt matrices B(ℓ) commute and are simultaneously
diagonalised by the Hecke eigenforms f ∈ S₂(Γ₀(p)), so the nontrivial eigenvalues
of A_L are Σ_{ℓ∈L} a_ℓ(f), bounded by Σ 2√ℓ (`hecke_bound`). For |L| ≥ 2 that is
larger than the graph Ramanujan bound 2√(d−1) (e.g. L = {2,3}: 6.29 vs 4.90), so
G(p, L) need not be Ramanujan. In the current data only 43–53 of the ~165
graphs for each such L are Ramanujan.

### Spectrum

ℓ+1 is an eigenvalue with multiplicity 1 because G(p, ℓ) is connected [Mestre,
*La méthode des graphes*, 1986; Pizer, *Ramanujan graphs and Hecke operators*,
Bull. AMS 1990]. The other n − 1 eigenvalues are the eigenvalues of the Hecke
operator T_ℓ on S₂(Γ₀(p)) (Eichler's correspondence, see Gross 1987, §5), whose
dimension is the genus of X₀(p), equal to n − 1. By Deligne's theorem they
satisfy |λ| ≤ 2√ℓ, so G(p, ℓ) is Ramanujan [Pizer 1990]. Correspondingly the
irreducible factors of det(x − A) other than x − (ℓ+1) are the Hecke polynomials
of the Galois orbits of newforms of level p (`charpoly_factor_degrees`).

## How we compute them

1. **Φ_ℓ from scratch** (`ssig/modpoly.py`). The roots of Φ_ℓ(X, j(τ)) are
   j(ℓτ) and j((τ+k)/ℓ), 0 ≤ k < ℓ. Their s-th power sum is

   $$ P_s = j(q^\ell)^s + \ell \sum_{\ell \mid m} c^{(s)}_m\, q^{m/\ell}, \qquad j(x)^s = \sum_m c^{(s)}_m x^m, $$

   a modular function holomorphic on the upper half-plane, hence a polynomial in j,
   determined by its principal part and constant term. Newton's identities give
   the coefficients of Φ_ℓ in X. All arithmetic is exact over Z.
2. **One supersingular j**: j = 1728 if p ≡ 3 (mod 4), j = 0 if p ≡ 2 (mod 3)
   [*AEC*, Example V.4.4, V.4.5]; otherwise a root λ ∈ F_{p²} of the Hasse
   polynomial H_p(λ) = Σ_{i=0}^{m} binom(m,i)² λ^i, m = (p−1)/2, mapped to
   j = 2⁸(λ²−λ+1)³ / (λ²(λ−1)²) [*AEC*, Thm V.4.1(b), Prop. III.1.7].
3. **All vertices**: the connected component of that j under 2-isogenies
   (roots of Φ₂(j, Y) over F_{p²}); the count is checked against the formula above.
4. **Edges**: roots with multiplicity of Φ_ℓ(j, Y) over F_{p²}, via FLINT. The
   generator asserts that each such polynomial splits completely.

## Automated checks (`tests/`)

* Φ₂ and Φ₃ agree with the classical coefficients.
* The vertex set found by the 2-isogeny search equals the set of all
  2⁸(λ²−λ+1)³/(λ²(λ−1)²) for λ ranging over **all** roots of H_p (an independent
  route through *AEC* Thm V.4.1(b)); e.g. for p = 37 it is {8, 3 ± √15}.
* Vertex count = Silverman's formula; Σ 1/w_j = (p−1)/12 (Eichler mass formula).
* The number of F_p-vertices equals ½h(−4p) for p ≡ 1 (mod 4), h(−p) for
  p ≡ 7 (mod 8) and 2h(−p) for p ≡ 3 (mod 8), with h computed independently by
  counting reduced binary quadratic forms [Delfs–Galbraith, *Computing isogenies
  between supersingular elliptic curves over F_p*, DCC 2016, §2].
* Self-adjointness w_{j'}A_{jj'} = w_j A_{j'j} holds exactly (checked on every graph).
* Ramanujan bound and trace(A) = Σ eigenvalues on every tested graph.
* Multi-degree: for p = 11, 37 and L = {2,3}, {3,5}, {2,3,5}, the eigenvalues of A_L are Σ a_ℓ(f).
* Hecke eigenvalues: for p = 11, 37 the nontrivial eigenvalues equal a_ℓ of the
  elliptic curves 11a, 37a, 37b [Cremona, *Algorithms for modular elliptic curves*, tables].

## Level structure Γ₀(N)

Code: `ssig/gamma0.py`, family `elliptic_gamma0`. Throughout p ≥ 5, N ≥ 2 with
gcd(N, p) = 1, and ℓ is a prime not dividing pN.

### The graphs

A vertex is a pair (E, C): E a supersingular elliptic curve over F̄_p and
C ⊂ E[N] a **cyclic** subgroup of order N, up to isomorphisms E → E′ carrying C
to C′. For N not squarefree "cyclic" matters: E[2] ⊂ E[4] has order 4 and is not
a Γ₀(4)-structure. An ℓ-isogeny φ maps (E, C) to (E/ker φ, φ(C)); φ(C) is again
cyclic of order N because gcd(ℓ, N) = 1 [Arpin 2024, where this graph is
defined and studied]. The adjacency matrix is

$$ A_{vv'} = \#\{ K \subset E[\ell] \text{ of order } \ell : (E/K, (C+K)/K) \cong v' \}, \qquad v = (E, C), $$

so every row sums to ℓ+1, and forgetting C maps the graph onto G(p, ℓ).

**Number of vertices.** E[N] ≅ (Z/N)² has ψ(N) = N∏_{q|N}(1+1/q) cyclic subgroups
of order N. The group Aut(E)/{±1}, of order w_E, permutes them (−1 fixes every
subgroup), and a vertex over E is an orbit. With w_v = #Aut(E, C)/2 the size of
the stabiliser, the orbit of C has w_E/w_v elements, hence

$$ \sum_v \frac{1}{w_v} = \psi(N) \sum_E \frac{1}{w_E} = \frac{(p-1)\,\psi(N)}{12}. $$

This is the Eichler mass formula for an Eichler order of level N in B_{p,∞}
[Voight, *Quaternion Algebras*, Ch. 26]. Under Deuring's correspondence the
vertices correspond to the left ideal classes of such an order, and A to its
Brandt matrix B(ℓ) [Arpin 2024; Pizer 1980]. The number of classes is given by
Eichler's class number formula [Pizer 1980, §1; Voight, Ch. 30]:

$$ H(p, N) = \frac{(p-1)\psi(N)}{12}
 + \frac14\Bigl(1 - \bigl(\tfrac{-4}{p}\bigr)\Bigr) \prod_{q \mid N} \Bigl(1 + \bigl(\tfrac{-4}{q}\bigr)\Bigr) [4 \nmid N]
 + \frac13\Bigl(1 - \bigl(\tfrac{-3}{p}\bigr)\Bigr) \prod_{q \mid N} \Bigl(1 + \bigl(\tfrac{-3}{q}\bigr)\Bigr) [9 \nmid N]. $$

**Spectrum.** The Brandt matrices of an Eichler order of level N act on
functions on the vertices as the Hecke operators T_ℓ act on
(Eisenstein line) ⊕ S₂(Γ₀(pN))^{p-new} [Pizer 1980; Hijikata–Pizer–Shemanske 1989]. So

$$ \#\text{vertices} = 1 + \dim S_2(\Gamma_0(pN))^{p\text{-new}} = 1 + g(X_0(pN)) - 2\,g(X_0(N)), $$

because the p-old subspace is two copies of S₂(Γ₀(N)) (f(z) and f(pz); Atkin–Lehner).
The genus of X₀(M) is computed from [Shimura, Prop. 1.40 and 1.43]. The
eigenvalues other than one copy of ℓ+1 are the a_ℓ(f), so |λ| ≤ 2√ℓ < ℓ+1 by
Deligne: ℓ+1 is a simple eigenvalue, the graph is connected, and it is Ramanujan.
A newform of level pM with M | N contributes with multiplicity σ₀(N/M); in
particular the nontrivial spectrum of G(p, ℓ) reappears σ₀(N) times.

**Self-adjointness.** w_{v'} A_{vv'} = w_v A_{v'v}, as for N = 1 (dual isogenies).

### How we compute them

*No torsion point is written down; everything stays in F_{p²}.*

1. **Models with scalar Frobenius.** For each supersingular j we fix
   y² = x³ + 1 (j = 0), y² = x³ + x (j = 1728), and
   y² = x³ + 3j(1728−j)x + 2j(1728−j)² otherwise.
   *Claim:* on these models the p²-Frobenius π equals [p] or [−p].
   *Proof.* E is supersingular, so [p] is purely inseparable of degree p²
   [Silverman, *AEC*, Thm V.3.1]. A purely inseparable isogeny of degree p²
   factors through the p²-Frobenius E → E^{(p²)} = E [*AEC*, Cor. II.2.12], so
   [p] = u∘π with u of degree 1, an automorphism of E. If j ≠ 0, 1728 then
   Aut(E) = {±1} and π = ±p. For j = 0 and j = 1728 the chosen models are
   defined over F_p and supersingular, so a_p = 0 (p ≥ 5) and π = π_p² = −p. ∎
   Consequently every finite subgroup of E is stable under Gal(F̄_p/F_{p²}),
   and its *kernel polynomial* h_C(x) = ∏ (x − x(P)), over the distinct
   x-coordinates of the nonzero points of C, lies in F_{p²}[x].
2. **Cyclic subgroups of prime-power order n = q^e.** Let D_n be the monic
   polynomial whose roots are the x(P), P ∈ E[n] ∖ 0, from the division
   polynomials [*AEC*, Exercise 3.7]. The roots of D_n / D_{n/q} are the x(P)
   with P of exact order n. For an irreducible factor f, in the field
   F_{p²}[x]/(f) we compute x(kP), 1 ≤ k ≤ ⌊n/2⌋, with the x-only doubling and
   differential addition formulas, and multiply out ∏ (X − x(kP)); by step 1
   the coefficients are constants. The code checks this, and that exactly
   q^e + q^{e−1} = ψ(q^e) subgroups are found.
3. **General N.** By the Chinese remainder theorem C = ⊕_{q^e ‖ N} C_q with C_q
   cyclic of order q^e, and φ(C) = ⊕ φ(C_q). So C is the tuple (h_{C_q})_q.
4. **Automorphisms.** Aut(E)/{±1} acts on x-coordinates by x ↦ ζx (ζ³ = 1) for
   j = 0, x ↦ −x for j = 1728, trivially otherwise [*AEC*, Thm III.10.1].
   Vertices over E are the orbits of tuples; w_v is the stabiliser order.
5. **Edges.** For each of the ℓ+1 kernel polynomials h_K of order ℓ (step 2),
   Vélu's formulas give the codomain y² = x³ + a′x + b′ and the map on
   x-coordinates X(x) = num(x)/den(x) [Vélu 1971; Kohel 1996, §2.4]:
   den = h_K², num = (ℓx − 2p₁)h_K² − 2(3x²+a)h_K′h_K + 4(x³+ax+b)(h_K′² − h_K h_K″)
   for ℓ odd, with p₁ the sum of the roots of h_K. The codomain is mapped to
   the fixed model of its j-invariant by x ↦ s·x with s² a′ = A, s³ b′ = B;
   s ∈ F_{p²} because both curves have scalar Frobenius, and for j = 0, 1728
   the choice of s only changes the image by an automorphism. Then φ(C_q) is
   the unique subgroup C′ of the target with h_{C′}(s·X(x)) ≡ 0 mod h_{C_q}(x):
   this says that the x-coordinates of φ(C_q) are roots of h_{C′}, and a cyclic
   group is determined by any generator.

### Automated checks (`tests/test_gamma0.py`)

For p ∈ {5, 7, 11, 13, 37, 61} and every N from 2 to 12 coprime to p:

* the vertex count equals both 1 + g(X₀(pN)) − 2g(X₀(N)) and Eichler's class
  number formula (two formulas that do not use the curve computation; they
  are also checked against each other for p < 400, N ≤ 60);
* Σ 1/w_v = (p−1)ψ(N)/12 exactly;
* forgetting C reproduces the N = 1 graph built from the modular polynomial
  Φ_ℓ (an independent computation), row by row;
* w_{v'}A_{vv'} = w_v A_{v'v}; A_ℓ and A_ℓ′ commute; ℓ+1 is a simple eigenvalue
  and all others satisfy |λ| ≤ 2√ℓ; the image subgroup in step 5 is unique.

Further: det(x − A) at level M divides det(x − A) at level N for M | N (the
map (E, C) ↦ (E, (N/M)C) intertwines the graphs); and the spectra for
(p, N) = (7,2), (5,3), (5,4), (7,3), (11,2), (5,6) equal ℓ+1 together with
a_ℓ of the elliptic curves 14a, 15a, 20a, 21a, 11a (twice) and 30a + 15a (twice)
[Cremona's tables].

## References

* D. A. Cox, *Primes of the Form x² + ny²*, 2nd ed., Wiley, 2013.
* C. Delfs, S. D. Galbraith, Computing isogenies between supersingular elliptic curves over F_p, *Des. Codes Cryptogr.* 78 (2016).
* B. H. Gross, Heights and the special values of L-series, *CMS Conf. Proc.* 7 (1987).
* J.-F. Mestre, La méthode des graphes. Exemples et applications, *Proc. Int. Conf. on Class Numbers and Fundamental Units*, Katata, 1986.
* A. K. Pizer, Ramanujan graphs and Hecke operators, *Bull. AMS* 23 (1990).
* J. H. Silverman, *The Arithmetic of Elliptic Curves*, 2nd ed., GTM 106, 2009.
* S. Arpin, Adding level structure to supersingular elliptic curve isogeny graphs, *J. Théor. Nombres Bordeaux* 36 (2024); arXiv:2203.03531.
* H. Hijikata, A. Pizer, T. Shemanske, The basis problem for modular forms on Γ₀(N), *Mem. AMS* 418 (1989).
* D. Kohel, *Endomorphism rings of elliptic curves over finite fields*, PhD thesis, Berkeley, 1996.
* A. Pizer, An algorithm for computing modular forms on Γ₀(N), *J. Algebra* 64 (1980).
* G. Shimura, *Introduction to the Arithmetic Theory of Automorphic Functions*, Princeton, 1971.
* J. Vélu, Isogénies entre courbes elliptiques, *C. R. Acad. Sci. Paris* 273 (1971).
* J. Voight, *Quaternion Algebras*, GTM 288, Springer, 2021.
* W. Castryck, T. Decru, B. Smith, Hash functions from superspecial genus-2 curves using Richelot isogenies, *J. Math. Cryptol.* 14 (2020).
