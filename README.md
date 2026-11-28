# ssig_db
A database of various types of supersingular isogeny graphs

## Browsing the database

`web/` is a static page for browsing and filtering the graphs by dimension, p, the set L of isogeny
degrees, level N, level structure, polarization and μ, and by any stored invariant (spectral gap, λ₂, diameter, ...). Click a row to see
the graph, its spectrum against the Ramanujan bound, and download the full graph.

**Random graph** opens a uniformly random graph among those matching the current filters. Its
**Local expansion** panel animates, from a chosen start vertex, either the random walk's
distribution (with total-variation distance to stationarity against the spectral bound
$\tfrac12\sqrt{(1-\pi(x))/\pi(x)}\,(\lambda_2/d)^t$) or growing BFS balls (with $|B_r|$ against the
$d$-regular tree and edge expansion against the Cheeger bound $(d-\lambda_2)/2$).

Run it locally from the repository root:

```sh
python3 -m http.server 8000
# open http://localhost:8000/web/
```

It reads `data/index.json` if present, otherwise the bundled sample in `web/sample/`
(regenerate with `python3 scripts/make_sample_data.py`). Filter state is kept in the URL, so a
filtered view can be shared as a link. The page needs no build step and can be hosted as-is on
GitHub Pages or any static host. Data format: [docs/DATA_FORMAT.md](docs/DATA_FORMAT.md).

Tests: `node --test web/tests/*.test.mjs`.
