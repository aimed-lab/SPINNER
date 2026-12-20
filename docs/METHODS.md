# SPINNER methods, data contract, and known limitations

SPINNER is the integration layer around three published AIMED Lab methods. It
does not modify them; it coordinates them and displays their real output. For
the algorithms themselves, read the papers.

## Pipeline

1. **Build** — paste or generate a weighted edge list (see the data contract
   below), or deep-link a network into the explorer.
2. **Score** — SPINNER calls the real engines:
   - **WIPER1 / WIPER2** rank the *edges* by in-path traversal.
   - **WINNER** ranks and optionally expands the *nodes*.
   The exact values the engines return are what SPINNER shows; missing values
   are shown as missing, never substituted.
3. **Explore** — the map-first explorer sizes nodes by WINNER and colors/weights
   edges by the selected metric (Raw / WIPER1 / WIPER2), with search, selection,
   and route planning over scored edges. Layout uses **DEMA** (or force/organic).
4. **Export** — tables (CSV / Excel / Markdown / Word) and a publication figure.

## Methods and citations

| Role | Method | Citation |
|---|---|---|
| Edge ranking | WIPER (+ WIPER2 path-aware extension) | Yue et al. 2019, *Quant Biol* — [doi:10.1007/s40484-019-0180-y](https://doi.org/10.1007/s40484-019-0180-y) |
| Node prioritization | WINNER | Nguyen et al. 2022, *Front Big Data* — [doi:10.3389/fdata.2022.1016606](https://doi.org/10.3389/fdata.2022.1016606) |
| Layout | DEMA | Weng et al. 2022, *Bioinformatics* — [doi:10.1093/bioinformatics/btac261](https://doi.org/10.1093/bioinformatics/btac261) |

SPINNER itself is unpublished — cite it as software (see [`CITATION.cff`](../CITATION.cff)).

## Data contract: edge weights

Edge weights are **interaction probabilities** and must be **strictly between 0
and 1** (`0 < w < 1`). This is the lab convention confirmed by Prof. Chen.

- A weight of **0** means *no* probability of interaction — such an edge is not
  part of the network. SPINNER does not filter edges for you: **threshold your
  PPI data with a confidence cut-off (for example keep only edges with
  `w ≥ 0.5`) *before* analysis**, and report the threshold with your study.
- A weight of **exactly 1** (common when an unweighted network is encoded as
  `1.0`) is rejected: use an interaction probability in `(0, 1)`.
- Invalid input (non-numeric, missing, out-of-range, self-loops, or the same
  pair with conflicting weights) is **rejected with the offending line
  numbers** rather than silently coerced. Node identifiers are kept verbatim
  (e.g. `007` is not rewritten to `7`).

Thresholding is the analyst's choice and stays with the study; the C-108
networks, for example, use explicit thresholds of 0.40, 0.70 and 0.90.

## Known limitations (WIPER engine; not changed here)

These are properties of the WIPER engine, outside SPINNER's integration layer.
SPINNER surfaces or explains them but does not alter the algorithm. Full detail
and reproductions are in
[`SCIENTIFIC_INTEGRITY_REPORT.md`](SCIENTIFIC_INTEGRITY_REPORT.md).

1. **WIPER2 ranking scale (barbell anomaly).** Edges that share no shortest path
   with any other edge (co-path degree 0) keep their path load as their score,
   on a different scale from the rest, so a true bridge can rank below side
   edges. SPINNER flags such edges with a `comparable` property; scores are
   unchanged.
2. **WIPER2 and near-unit weights.** WIPER2 can fail on networks containing an
   edge with weight within ~1e-12 of 1. Exact `1.0` is now rejected as input, so
   only weights like `0.99999999999999` remain affected; SPINNER explains the
   failure instead of substituting values.
3. **WIPER p-values.** The fitted-normal branch flags the *lowest*-scoring edges
   as significant while the empirical branch does not; the two branches are not
   consistent. SPINNER reports the engine's values as-is.

Decisions on items 1–3 belong to the WIPER engine repository
([`aimed-lab/WIPER`](https://github.com/aimed-lab/WIPER)); the report lists
options for each.
