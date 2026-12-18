# SPINNER scientific-integrity fixes: implementation report

Branch `claude/bold-hawking-r4rinn`, based on `1ea99b3` (SPINNER 1.145).
**Status: for review. Not merged, not deployed.**

> **Update after Prof. Chen's review.** Prof. Chen agreed with the findings
> and set the weight rule: edge weights are probabilities of interaction and
> must be **strictly between 0 and 1** (`0 < w < 1`). SPINNER now rejects
> weights of exactly 0 or 1 (as well as negative or > 1 values) with line
> numbers, instead of accepting them. This removes the zero-weight handling
> described in the first version of this report, and it means exact 1.0
> weights no longer reach WIPER2. Weights within about 1e-12 of 1 (e.g.
> 0.99999999999999) are valid but can still trigger the WIPER2 engine issue
> in §2 P0-5 / §4.2, so that explanation remains. The network generator keeps
> generated weights within 0.001–0.999.
>
> Prof. Chen also confirmed that a zero weight means no probability of
> connection and should not be replaced by a calculated value; PPI data should
> be filtered with a confidence threshold (e.g. weight ≥ 0.5) **before**
> analysis. The error for zero-weight edges now recommends exactly that, and
> the README and integration guide show how to apply the threshold. SPINNER
> does not threshold edges itself, so the choice stays with the analyst and is
> reported with the study (the C-108 networks already use explicit thresholds
> of 0.40, 0.70 and 0.90).

## 1. Scope and ground rules

- **The requested codebase audit was not available in this session.** It was
  not in the repository, its branches, the user's artifacts or the connected
  Box account. The P0 list below therefore comes from an independent audit of
  the scoring path: the SPINNER backend, the browser client, the Vercel
  function, and the WIPER and WINNER code SPINNER calls. Every item was
  reproduced on synthetic networks before it was changed. **Please reconcile
  this list with the original audit's P0 list.**
- **WIPER1, WIPER2 and WINNER were not modified.** All fixes are in the
  SPINNER integration layer. Findings that would need an algorithm change
  (§4) are documented with options for Professor Chen to decide; none were
  implemented.
- No approximations, default scores, confidence-weight changes or network
  pruning were introduced. Where the old code silently coerced, dropped or
  substituted data, the new code now rejects the input, reports what
  happened, or shows the value as missing.
- The scientific fixes came first. Performance was measured but not
  optimised (§7).
- The change was independently reviewed in two rounds (§11). Each round found
  a blocking issue (raw weights under WIPER labels; then a default probability
  in the trip planner) and several over-claims. All findings were fixed and
  covered by tests before this report was finalised.

Software: SPINNER 1.145 (`1ea99b3`), wiper-net 0.1.0 (`b06bb9d`), winner-net
0.1.1 (`28efa1c`), Python 3.13, NumPy 2.5.5, SciPy 1.18.1, pandas 3.1.2.
These are the same engine commits as the C-108 validation
(`SPINNER_WIPER2_LIMITATION.md`).

## 2. Findings

| ID | Severity | Finding | Where | Disposition |
|---|---|---|---|---|
| P0-1 | Critical | Browser fabricates WIPER1/WIPER2/WINNER scores whenever `/api/analyze` fails | `web/index.html` | **Fixed** (removed) |
| P0-2 | Critical | UI shows raw weight / raw rank labelled as the WIPER1/WIPER2 value when an engine score is missing, and the trip planner gives such edges (and zero-weight edges) a default probability of 1e-6 | `web/app.js` `edgeValue`, `edgeRank`, `routeProbability` | **Fixed** (found by the independent review) |
| P0-3 | Critical | Bad input silently coerced or pruned; node IDs rewritten | `webapp.read_interactions_text` → `wiper.io.normalize_interactions` | **Fixed** in SPINNER (validation) |
| P0-4 | High | WIPER2 ranks co-path-degree-0 edges on a different scale (barbell anomaly) | `wiper.pathflow.winner_initial_score` + restart | **Flagged** in SPINNER; engine decision needed (§4.1) |
| P0-5 | High | WIPER2 often fails on networks containing a weight-1.0 (or within ~1e-12 of 1) edge; whether it fails depends on structure and node order. Exact 1.0 is now rejected as input (0 < w < 1), so only weights within ~1e-12 of 1 remain affected | `wiper.pathflow._dijkstra_all_predecessors` | **Explained** in SPINNER; engine decision needed (§4.2) |
| P1-1 | Medium | Failure messages advise users to "break tied edge weights" (alter data) and attribute memory/overflow errors in any engine to tied-path enumeration | `webapp._describe_overflow` | **Fixed** |
| P1-2 | Medium | WIPER p-values: the fitted-normal branch flags *low*-scoring edges significant; the empirical branch does not | `wiper.stats.ranking_pvalues` | Engine decision needed (§4.3) |
| P1-3 | Medium | Path-load detail ignores the request's `maxPathsPerPair`; the Vercel function does not forward it | `webapp._pathflow_debug`, `api/analyze.py` | **Fixed** |
| P1-4 | Medium | A failed analysis leaves the previous network's scores on screen | `web/app.js` `analyze()` | **Fixed** |
| P1-5 | Medium | No record of engine versions or parameters in responses | `webapp` | **Fixed** (`summary.provenance`) |
| P1-6 | Low | Docs advise "break tied edge weights" and "lower `maxPathsPerPair`" (the latter is backwards) | `docs/INTEGRATION.md` | **Fixed** |
| — | Not an issue | SPINNER's default 80 iterations vs. engine defaults (WIPER 200, WINNER 100) | — | Measured: converged (§6); recorded in provenance |

### P0-1: fabricated scores in the browser

`index.html` replaced `window.fetch`. Any `/api/analyze` call that threw or
returned a non-2xx status was answered locally with **HTTP 200** and values
built from degree and weight heuristics (`ufc1 = w·(1+0.25·hub)·…`,
`pathLoad = 0.6·w + 0.4·hub/8`, WINNER = sum of incident fake WIPER2 scores).
Nothing marked them as fabricated, and they flowed into the tables and
exports. This happened on the public site's own **429 rate limit**, on
**400 invalid input**, on **5xx/timeouts**, and when the backend was
unreachable.

Browser reproduction with `validation/browser_fabrication_check.js`
(Chromium, serving the real `index.html` + `app.js`):

| Backend reply | Before (1.145) | After |
|---|---|---|
| 429 rate limit | `200 OK`, 3 edges, WIPER2 `score 1.9016, pathLoad 0.669, rank 1` | `429`; UI shows "HTTP 429 from backend" |
| 400 bad input | `200 OK`, same fabricated values | `400`; UI shows the error |
| unreachable | `200 OK`, same fabricated values | fetch rejects; UI shows "Analysis failed: Failed to fetch" |

### P0-2: raw weights shown under WIPER labels

If an edge had no score for the selected metric, `edgeValue()` returned
`rawWeight` and `edgeRank()` returned `rawRank`. Those values then appeared
as "WIPER2 W", "WIPER2 rank", in search results and in the "shown network"
export's `score` column. This happened:

- whenever an engine was not computed, which the default view
  (`metric: "wiper2"`) hits for every network with a weight-1.0 edge that has
  a further neighbour;
- for every zero-weight edge;
- for WIPER1-only novel edges under WIPER2.

Fix:

- Missing scores are `null` and shown as missing. Edges without a score in
  the selected metric are not drawn, and the status badge says how many
  (e.g. "3/4 edges shown (1 without a WIPER2 score hidden)").
- If the selected engine was not computed for the whole network, the view
  switches to the labelled **Raw** metric and posts a notice; the legend reads
  "WIPER2: no scores for this network" if the user selects it anyway.
- **Trip planner:** `routeProbability()` returned `1e-6` for any missing or
  non-positive value, so edges without a WIPER2 weight, and zero-weight edges,
  were routable with an invented probability and reported under the "WIPER2"
  badge (e.g. leg `A→D p 0.000 · −log p 13.816` = −ln 1e-6). Now such edges are
  not traversable in that mode. If no route remains, the message says how many
  edges lack a value. The route mode also switches to Raw when its engine was
  not computed, and the trip summary uses the route mode's own label.
  Open item: WIPER W values ≥ 1 are still capped at 0.999999 for routing, as
  before. Whether WIPER W should be read as a probability for routing is a
  question for the maintainers.

End-to-end checks: with the real backend and an all-1.0 square, the metric
switched to `raw` with the notice "WIPER2 was not computed for this network
(see warnings), so the view switched to Raw weights. No WIPER2 values are
shown." The reviewer's own Chromium scripts, re-run on the final code, show
the trip A→F routed in Raw mode on real weights only, and no stale legend,
route or scores after a failed analysis.

### P0-3: silent coercion and pruning of input

The old reader parsed with pandas and called `wiper.io.normalize_interactions`.
That function turns non-numeric weights into 0 and clips weights to [0, 1].
(The valid range is now strictly `0 < w < 1`; see the update at the top.)
Edges of weight 0 are absent from every engine's adjacency (`adj > 0`), so
they **vanished from WIPER1, WIPER2 and WINNER** while still being counted in
the raw table and in `inputEdgeCount`, with no warning.

| Input | Before | After |
|---|---|---|
| `B C abc` | weight 0 → edge silently unscored | rejected: "not a number on line 2" |
| `B C` (no weight) | weight 0 → silently unscored | rejected: "fewer than three fields: line 2" |
| `C D 1.7` / `D E -0.4` | clipped to 1.0 / 0.0 | rejected: "must lie strictly between 0 and 1 (0 < w < 1); out of range on line 3 … line 4" |
| `C D 0` / `C D 1.0` | 0: silently unscored; 1.0: accepted (WIPER2 often failed) | 0: rejected with "A weight of 0 means no probability of interaction … filter the network before analysis with a confidence threshold (for example, keep only edges with weight >= 0.5)"; 1.0: rejected as out of range (0 < w < 1) |
| `A B 0.9` … `A B 0.2` | last (0.2) silently kept | rejected: "A-B: 0.9 (line 1) vs 0.2 (line 5)" |
| first line `A B 0.9x`, `A B NA`, `A B high` | silently dropped as a "header" | rejected with line 1 (see header rule below) |
| node IDs `007`, `0123`, `7157` | rewritten to `7`/`7.0`, `123`, `7157.0`; distinct IDs could merge | kept verbatim |
| self-loop `C C 0.5` | silently dropped | excluded (no formulation uses them) and listed with a warning |
| `A B 0.9` and `B A 0.9` | silently merged | merged and listed with a warning |

**Header rule:** the first line is a header only if all three hold:

- its weight field is not a number;
- it is not a missing-value marker (`NA`, `N/A`, `null`, `-`, …);
- it does not start like a number (`0.9x`, `0,9`, `0.9 # note`).

So real headers such as `node1 node2 weight` and `a b -log10p` are accepted,
while a first edge with a mistyped weight is rejected. **Whenever a line is
taken as a header, it is reported** in `summary.notices` and in the explorer
("Line 1 was read as a column header: …"), so no line is dropped silently.
Remaining ambiguity: a first edge with a word as its weight (`A B high`) is
read as a header, but the notice makes that visible. A header label that
starts with a digit (`2nd`) is rejected; rename it or prefix it with `#`.

**Fidelity:** the validated rows still go through
`wiper.io.normalize_interactions`. A test compares the new reader with an
inline copy of the 1.145 reader on 11 valid inputs: delimiters, headers,
comments, CRLF, quoting, UTF-8 BOM, scientific notation, extra columns,
repeated pairs, self-loops, zero and 1.0 weights, and Unicode names. Node
names, row order and weight bits are identical in every case.

### P0-4: WIPER2 co-path-degree-0 edges (the C-108 barbell case)

Reproduced exactly as reported in `SPINNER_WIPER2_LIMITATION.md`. On the
barbell with all weights 0.9, WIPER1 ranks the bridge C–D first, but WIPER2
ranks A–B and E–F (UFC 4.505) above C–D (UFC 2.915).

Mechanism, verified in the source and independently by the reviewer:

- A–B lies on the shortest path of its own pair only, so its row of the
  co-path graph `WP·WPᵀ` is empty.
- `winner_initial_score` therefore sets W[0] = path load (1.0) for A–B,
  whereas connected edges start from the WINNER `wdeg²/deg` of co-path weights
  (C–D 0.892; A–C 0.161).
- `winner_restart_iteration_cpu` adds a self-loop to empty rows, so A–B keeps
  W = 1.0.

Two quantities in different units end up ranked on one scale.

Prevalence (§5 panel): 12–29% of WIPER2 edges have co-path degree 0. Most
have path load 0: they are bypassed edges, score 0 and rank last, which is
consistent. The ones where the scale mismatch matters (co-path degree 0 and
positive path load) were 0–4 per random graph and ranked mid-to-low there
(e.g. 180th of 236). In the barbell they rank **first**.

SPINNER fix, annotation only: every WIPER2 edge carries `coPathDegree` and
`copathIsolated`. Edges that are co-path-isolated and have W[0] > 0 also get
`comparable: false` and a `note`, a warning, and a caution in the UI.
**Scores and ranks are unchanged.**

### P0-5: weight-1.0 edges break WIPER2

Since Prof. Chen's rule (`0 < w < 1`), exact 1.0 is rejected at input, so the
cases below with weight 1.0 now return a 400 with line numbers. The engine
issue remains for valid weights within about 1e-12 of 1 (the last two rows of
the table), and still needs a decision (§4.2). The table records what was
observed before the rule was applied.

`_cost_matrix` maps weight 1.0 to cost `-log(nextafter(1,0)) ≈ 1.1e-16`. That
is below `tie_tolerance = 1e-12`, so Dijkstra accepts a "tie" back across the
edge and records **cyclic predecessors** (u→v and v→u). `_enumerate_paths`
then recurses until Python's recursion limit, or until the path cap if that
is lower. **No cycle in the graph is needed**: the path A–B(0.9)–C(1.0)–D(0.8)
fails, and so does a weight of 0.99999999999999. Failure is not guaranteed:
it depends on node order (`A B 1.0 / B C 0.9 / C D 0.8` scores fine, while
the mirror `X A 0.5 / A B 1.0 / B C 0.9` fails). SPINNER counts an edge as
near-1.0 when a there-and-back step over it costs no more than the tie
tolerance (2·cost ≤ 1e-12), which matches where the failure starts (verified
at cost 4.9e-13 fails, 5.1e-13 does not).

| Network | Before | After |
|---|---|---|
| square, all 1.0 | WIPER2 skipped: "maximum recursion depth exceeded … Try a sparser subnetwork or break tied edge weights" | "WIPER2 not computed — exceeded Python's recursion limit while enumerating tied shortest paths. The network has 4 edge(s) with weight 1.0 (or within WIPER2's tie tolerance of 1.0) … known WIPER2 engine limitation … No approximate values are substituted." |
| path with one 1.0 edge | same as above | same explanation (1 edge) |
| weight 0.99999999999999 | same as above | same explanation (detected by WIPER2's own cost formula) |
| any of these with `maxPathsPerPair=3` | "too many tied shortest paths" | path-cap message, plus the weight-1.0 explanation and "raising maxPathsPerPair will not help" |
| triangle with one 1.0 edge | scored. The predecessor cycle sits on pairs never enumerated (source index > target) | unchanged; scored |

In the independent reviewer's random panel, 147 of 150 networks containing a weight-1.0
edge had no WIPER2. Under production server settings (recursion limit 60,000,
256 MB stacks) the failure stays contained: 0.7 s and 144 MB peak under a
4 GB cap.

### P1-1: failure messages

**Correction to an earlier draft:** 1.145 did not relabel `RecursionError` as
"too many tied shortest paths". It printed the exception text. The actual
defects were:

- every engine failure ended with "Try a sparser subnetwork or **break tied
  edge weights**", which advises altering the data;
- `MemoryError` was described as "ran out of memory enumerating tied shortest
  paths" even for WIPER1 and WINNER, which do not enumerate paths;
- `OverflowError` was described as "too many tied shortest paths".

Now each failure states its real cause, mentions path enumeration only for
WIPER2, explains near-1.0 weights where relevant, and ends with "No
approximate values are substituted."

## 3. Changes

| File | Change |
|---|---|
| `src/spinner/web/index.html` | Removed the `window.fetch` interceptor / `localAnalyze` (−115 lines) |
| `src/spinner/web/app.js` | `edgeValue` / `edgeRank` return null instead of raw values; `clearResults()` on failure; `ensureMetricAvailable()`; WIPER2 caution in reason, tooltip and details |
| `src/spinner/webapp.py` | `parse_edge_list` / `InputValidationError` (BOM, header rule, verbatim IDs, quoted fields, original tokens in messages); precise, engine-specific failure messages; WIPER2 `coPathDegree` / `copathIsolated` / `comparable`; path-load detail uses the request's cap; `summary.input` (capped `{count, items}` listings) and `summary.provenance` (engine defaults read from the installed signatures, fail-safe) |
| `api/analyze.py` | Forwards `maxPathsPerPair` |
| `tests/test_scientific_integrity.py` | 60 regression tests |
| `validation/` | Synthetic panel, exact before/after comparison, Python and browser reproduction scripts |
| `README.md`, `docs/INTEGRATION.md`, `CHANGELOG.md` | Document the behaviour; remove the "fabricated fallback" feature and the advice to alter weights |

API compatibility:

- Valid requests return the same fields as before, plus new ones.
- `summary.input` is new.
- Inputs that used to be silently coerced now return 400 with line numbers.

## 4. Engine-level decisions for the maintainers (not implemented)

Each of these changes WIPER's behaviour, so each needs Professor Chen's
decision and independent re-validation (including the C-108 networks) before
integration.

### 4.1 WIPER2 initial score for co-path-isolated edges

Options:

- (a) Keep as is, with SPINNER's `comparable` flag (current state).
- (b) Use the same units for isolated edges, e.g. apply `wdeg²/deg`
  consistently, which gives 0 at degree 0.
- (c) Rank isolated edges separately.
- (d) Let an edge's own pair contribute to the co-path graph (e.g. keep the
  diagonal) before initialisation.

### 4.2 WIPER2 tie handling for zero-cost (weight ≈ 1.0) edges

Options:

- Enumerate only simple paths.
- Accept a tied predecessor only if it does not close a cycle.
- Use exact zero cost for weight 1.0 together with a relative tie tolerance.

A tie through a weight-1.0 edge is real (0.9 × 1.0 = 0.9), so ties stay in
the model. Ties also make path credit discontinuous: changing 1.0 to 0.999999
moves A–B's path load in the triangle from 1.897 to 1.0. The chosen rule
should be stated in the method description.

### 4.3 WIPER p-value tails (`wiper.stats.ranking_pvalues`)

The fitted-normal branch uses `norm.cdf` below the median, so the *lowest*
scores get the smallest p-values:

- On a standard-normal sample, 18 of 262 below-median values are flagged
  `*`/`**`.
- On a 60-node BA network, 15 WIPER1 and 11 WIPER2 below-median edges are
  flagged significant.

The empirical branch gives the same low values p ≈ 1. Please confirm against
the paper whether the test is one-sided (upper tail). SPINNER shows the
significance marks unchanged.

## 5. Before/after comparison against the existing algorithms

`validation/run_panel.py` captured every value from the unchanged baseline
(`1ea99b3`, separate worktree) and from this branch.
`validation/compare_runs.py` compares them with exact `==`, no tolerance. The
panel has 13 deterministic synthetic networks: barbell, path, star, two
squares with a bridge, ring of cliques, BA 30/60/120, ER 40/80, tied 4×4 grid,
a square and a triangle whose weights are 0.99999999999999 (valid under
`0 < w < 1`, but within WIPER2's tie tolerance of 1; these replaced the
earlier all-1.0 networks once 1.0 became invalid input). The table below is
from the re-run after that change.

| Network | Values compared | Exact differences | Time before (s) | Time after (s) | Warnings before → after |
|---|---:|---:|---:|---:|---|
| ba_120_s11 | 5912 | 0 | 0.19 | 0.18 | 0 → 1 |
| ba_30_s1 | 1412 | 0 | 0.04 | 0.04 | 0 → 0 |
| ba_60_s7 | 2912 | 0 | 0.06 | 0.06 | 0 → 1 |
| barbell | 190 | 0 | 0.74 | 0.74 | 0 → 1 |
| er_40_s5 | 2060 | 0 | 0.05 | 0.05 | 0 → 1 |
| er_80_s9 | 3250 | 0 | 0.08 | 0.08 | 0 → 1 |
| grid_tied_4x4 | 624 | 0 | 0.04 | 0.04 | 0 → 0 |
| path4 | 90 | 0 | 0.03 | 0.03 | 0 → 0 |
| ring_of_cliques | 712 | 0 | 0.04 | 0.04 | 0 → 1 |
| square_near_one | 72 | 0 | 0.10 | 0.10 | 1 → 1 (reworded) |
| star6 | 174 | 0 | 0.03 | 0.03 | 0 → 0 |
| triangle_near_one | 112 | 0 | 0.62 | 0.62 | 0 → 0 |
| two_squares_bridge | 246 | 0 | 0.03 | 0.03 | 0 → 0 |

**17,766 values compared, 0 differences.** The comparison covers every raw
weight and rank; every WIPER1 and WIPER2 W[0], UFC[0], final W, UFC, log UFC,
rank, p-value, significance and path load; and every WINNER initial, final and
normalised score and rank. The only changes are new or reworded warnings (the
WIPER2 `comparable` warning on 6 networks). Run time is unchanged.

Further evidence:

- **Direct engine calls:** tests assert exact equality between SPINNER's
  WIPER1, WIPER2 and WINNER values and direct `run_wiper1`, `run_wiper2` and
  `run_winner` calls on a BA network.
- **Legacy-reader parity:** a test checks the new reader against the 1.145
  reader (§2, P0-3).
- **Reviewer's fuzz test:** 3,000 random valid edge lists gave identical
  engine input frames under the old and new readers. 230 random networks gave
  identical `analyze_edges_text` outputs once the new annotation fields were
  removed.

## 6. Iteration count (checked; not an issue)

On BA-60, 80 vs. 200 iterations give Spearman = Kendall = 1.000 and identical
top-10 sets. The largest UFC difference is 1.0e-6 for WIPER1 and 0 for
WIPER2. The defaults were left unchanged and are now recorded in
`summary.provenance`, including WINNER's `max_iter − 1` propagation steps.
Re-check on the C-108 networks, where mixing may be slower.

## 7. Performance (measured; deferred until the fixes are approved)

| Network | WIPER1 | WIPER2 (all cores) | SPINNER path-load detail (1 core) | WINNER |
|---|---:|---:|---:|---:|
| BA-120, 236 edges | 0.015 s | 0.045 s | 0.073 s | 0.002 s |
| BA-400, 796 edges | 0.110 s | 0.431 s | 0.901 s | 0.005 s |
| BA-800, 1,596 edges | 0.424 s | 1.485 s | 4.231 s | 0.011 s |

The largest cost is SPINNER's second, single-threaded path-credit pass, which
only produces the path-load column. Proposed next steps, for approval:

1. Run that pass with `n_jobs=-1`. WIPER's own test asserts that parallel and
   serial results are identical.
2. Have WIPER return `path_load` so the second pass is not needed (an engine
   API change).
3. Use `n_jobs=1` for tiny graphs, where joblib start-up dominates (barbell:
   0.74 s).

## 8. Tests

- **SPINNER: 67 passed** (7 existing + 60 new).
- **WIPER: 20 passed, 3 skipped.** The skipped historical-file tests need the
  PI's local data.
- **WINNER: 13 passed, 1 skipped.** The engine suites are unchanged.
- **Mutation check:** each of these regressions, re-introduced one at a time,
  makes the suite fail:
  - dropping BOM handling;
  - the raw-weight fallback in `edgeValue`;
  - the old header rule;
  - removing the range check;
  - the 1e-6 default probability in the trip planner.

The new tests pin:

- **Frontend:** no fetch reassignment in any spelling; no raw values under
  engine labels and no default probability in the trip planner (the real
  `app.js` functions are executed in Node); results, legends and route
  cleared on failure.
- **Input:** 19 rejection cases with line detail (including weights of
  exactly 0 and 1); header detection and
  header notices; header-only input; BOM;
  verbatim IDs; CSV quoting; legacy-reader parity on 11 inputs; structural
  exclusions reported.
- **Engine fidelity:** exact equality with direct WIPER1, WIPER2 and WINNER
  calls.
- **WIPER2 annotations:** the barbell `comparable` flags with unchanged scores
  and the engine's co-path degree; bypassed edges not flagged.
- **Failure messages:** near-1.0 failures on the square, the path and the
  near-1 weight; the near-1.0 detection band; the path-cap variant ("will not
  help"); five
  failure-attribution cases.
- **Plumbing:** path cap passed through; provenance recorded; Vercel
  forwarding.

## 9. Reproducing

```bash
python -m venv venv && . venv/bin/activate
pip install -e ../WIPER/python -e ../WINNER/python -e . pytest networkx
python -m pytest -q tests
python validation/reproduce_issues.py                 # also run with PYTHONPATH=<baseline>/src
git worktree add ../spinner-base 1ea99b3
PYTHONPATH=../spinner-base/src python validation/run_panel.py before.json
python validation/run_panel.py after.json
python validation/compare_runs.py before.json after.json
NODE_PATH=$(npm root -g) node validation/browser_fabrication_check.js src/spinner/web   # needs Playwright
```

## 10. Limitations

- Not reconciled with the original audit document, which was unavailable.
- Validated on synthetic networks only. Re-run the C-108 B0/G1/G2 networks
  before release. On valid input the results will be identical; inputs that
  were silently coerced before will now be rejected.
- Only the CPU path was exercised; the CUDA/MPS (float32) paths were not
  tested.
- The UI cannot set `maxPathsPerPair`. It always uses 1024.

## 11. Independent review

The diff, not the author's conclusions, was given to a separate reviewer
agent. It checked fidelity (fuzzing and full-output comparison), validation
logic, engine claims against the source, exception handling, the frontend and
test quality. Each finding and how it was resolved:

| Finding | Severity | Resolution |
|---|---|---|
| UI shows raw weights as WIPER scores when a score is missing | Blocking | Fixed (P0-2); tested by running the real JS functions |
| UTF-8 BOM split a node into two (`A` vs `\ufeffA`); fidelity regression | Should-fix | Fixed; BOM test and legacy-parity corpus |
| Malformed first lines (`NA`, `high`) still dropped as a header | Should-fix | New header rule; tests |
| Zero-weight warning wrong with `includeNovel` | Should-fix | Reworded; test |
| Weight-1.0 failure described as needing a cycle; near-1 weights missed; path-cap variant mis-attributed; old message misstated in CHANGELOG | Should-fix | All corrected (P0-5, P1-1); tests |
| Fidelity tests circular for the parser; weak assertions; plain-text frontend test | Should-fix | Legacy-parity test, stricter assertions, JS execution test, mutation check |
| Report not committed | Should-fix | Committed |
| Header labels like `-log10p` rejected | Nit | Accepted now; test |
| Conflict message rounding | Nit | Quotes the original tokens; test |
| RecursionError wording for non-path engines | Nit | Engine-specific; test |
| Hard-coded WINNER σ; provenance lookups could fail a request | Nit | Single constant; `.get()` lookups |
| O(E) listings in `summary.input` | Nit | Capped at 50 items with exact counts |
| Stale results after a failed analysis | Nit | Cleared (P1-4) |
| UI cannot raise `maxPathsPerPair` | Nit | Documented (§10) |
| Wrong usage line in the browser script | Nit | Fixed |

Second round (re-review of the fixes above):

| Finding | Severity | Resolution |
|---|---|---|
| Trip planner substitutes p = 1e-6 under the "WIPER2" label; trip summary used the edge-metric label | Blocking | Fixed (P0-2); Node-executed route test; mutation check |
| Header rule still dropped some bad first lines silently (`0.9x` with unused endpoints, `0,9`, `0.9 # note`) and rejected real headers whose labels are node names | Should-fix | Number-like rule plus a visible header notice; header-only error; tests |
| Docs overstated when WIPER2 fails on weight-1.0 edges | Should-fix | Reworded (depends on structure and node order) |
| Near-1.0 detection flagged weights that do not fail (needs 2·cost ≤ tol) | Should-fix | Band corrected; boundary tests at 4.9e-13 / 5.1e-13 / 1e-12 |
| Failure state left legend, route and other panels; export threw after a failure; route panel carried over to a new network | Should-fix | Cleared; exports report "no results"; route reset on each analysis |
| Unscored edges hidden without explanation; placeholder legend scale; unstable sort; weak novel-edge test; CHANGELOG overstatements | Nits | Status badge count; "no scores" legend; stable comparator; strict assertion; CHANGELOG corrected |

The reviewer reported no problems in:

- fidelity, beyond the BOM case: 3,000 fuzzed inputs and 230 full runs;
- the engine claims about co-path degree, `coPathDegree` and WINNER's
  `max_iter − 1` steps;
- exception handling: nothing newly swallowed;
- removal of the fetch interceptor.
