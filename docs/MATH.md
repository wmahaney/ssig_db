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

## References

* D. A. Cox, *Primes of the Form x² + ny²*, 2nd ed., Wiley, 2013.
* C. Delfs, S. D. Galbraith, Computing isogenies between supersingular elliptic curves over F_p, *Des. Codes Cryptogr.* 78 (2016).
* B. H. Gross, Heights and the special values of L-series, *CMS Conf. Proc.* 7 (1987).
* J.-F. Mestre, La méthode des graphes. Exemples et applications, *Proc. Int. Conf. on Class Numbers and Fundamental Units*, Katata, 1986.
* A. K. Pizer, Ramanujan graphs and Hecke operators, *Bull. AMS* 23 (1990).
* J. H. Silverman, *The Arithmetic of Elliptic Curves*, 2nd ed., GTM 106, 2009.
* S. Arpin, Adding level structure to supersingular elliptic curve isogeny graphs, arXiv:2203.03531 (2022).
* W. Castryck, T. Decru, B. Smith, Hash functions from superspecial genus-2 curves using Richelot isogenies, *J. Math. Cryptol.* 14 (2020).
