# SPINNER user guide

**network SPINNER** — *Seeded Protein Interaction Network Neighborhood Expansion
& Ranking* — is a map-first explorer for weighted biomolecular interaction
networks. Paste a weighted edge list, and SPINNER scores the **edges** (WIPER1 /
WIPER2) and the **nodes** (WINNER) with the lab's published engines, then lets you
explore, search, route through, and export the result.

This guide covers how to use every tool in the app, the concepts behind it, and
where to read more. For a one-line definition of any term, see the
[Glossary](GLOSSARY.md). For the science, see [Methods](METHODS.md). To wire
SPINNER into another tool or call it headlessly, see
[Integration](INTEGRATION.md).

Live app: <https://spinner.aimed-lab.org> · Run it locally: see
[Run locally](#run-it-locally).

---

## Contents

- [Core ideas in 60 seconds](#core-ideas-in-60-seconds)
- [The workflow: Build → Score → Explore → Export](#the-workflow-build--score--explore--export)
- [Getting started (3 steps)](#getting-started-3-steps)
- [The data contract (read this before you paste)](#the-data-contract-read-this-before-you-paste)
- [Tool reference](#tool-reference)
  - [The workflow rail](#the-workflow-rail)
  - [Build network](#build-network)
  - [The map (canvas)](#the-map-canvas)
  - [Edge size panel](#edge-size-panel)
  - [Node size panel](#node-size-panel)
  - [Layout](#layout)
  - [Search](#search)
  - [Directions (route planning)](#directions-route-planning)
  - [Selection details](#selection-details)
  - [Results table](#results-table)
  - [Commands](#commands)
  - [Export](#export)
  - [Methods & citations dialog](#methods--citations-dialog)
  - [Version pill & What's new](#version-pill--whats-new)
- [Concepts](#concepts)
- [What the scores mean](#what-the-scores-mean)
- [Scientific integrity](#scientific-integrity)
- [Run it locally](#run-it-locally)
- [References](#references)

---

## Core ideas in 60 seconds

- A **network** here is a set of **edges** (pairs of interacting molecules) each
  carrying a **weight** — the *probability that the two interact*, strictly
  between 0 and 1.
- SPINNER runs three real engines and shows their **actual output**. It never
  invents a score: a value that an engine did not compute is shown as missing,
  not faked.
  - **WIPER1 / WIPER2** rank the **edges** (which interactions matter most).
  - **WINNER** ranks the **nodes** (which molecules matter most) and sets each
    node's size on the map.
- You choose which score drives the picture (edge color/width, node size), cull
  to the strongest part of the network, search it, plan a route between two
  nodes along scored edges, and export publication-ready tables and a figure.

---

## The workflow: Build → Score → Explore → Export

1. **Build** — paste or generate a weighted edge list, or open a deep link that
   carries one.
2. **Score** — SPINNER calls the engines and returns real WIPER1 / WIPER2 /
   WINNER values (or clearly marks what could not be computed).
3. **Explore** — the map sizes nodes by WINNER and colors/weights edges by the
   metric you pick, with search, selection, culling, and route planning.
4. **Export** — tables (CSV / Excel / Markdown / Word) and a self-contained
   publication figure; or hand the node scores to GeneTerrain.

---

## Getting started (3 steps)

1. **Paste a network.** Open the app, and in **Build network** paste a weighted
   edge list — three columns, `node1  node2  weight`, one edge per line:

   ```tsv
   A	B	0.92
   B	C	0.88
   A	C	0.41
   ```

   No data handy? Click **Random** or **Scale-free** to generate a demo network.

2. **Score it.** Click **Run analysis**. SPINNER runs the engines and draws the
   map: node size = WINNER, edge color/width = the selected edge metric.

3. **Explore and export.** Use the **Edge size** / **Node size** panels to change
   what the map emphasizes, **Search** to find a molecule, **Directions** to
   trace a path, then **Export** a table or figure.

---

## The data contract (read this before you paste)

Edge weights are **interaction probabilities** and must be **strictly between 0
and 1** (`0 < w < 1`). This is the lab convention (confirmed by Prof. Chen).

- **0 means no interaction.** A zero-weight edge is not part of the network.
  SPINNER does not filter for you — **threshold your PPI data with a confidence
  cut-off (for example keep only `w ≥ 0.5`) _before_ analysis**, and report the
  threshold with your study.
- **Exactly 1 is rejected.** An unweighted network encoded as `1.0` is not a
  valid probability; use a value in `(0, 1)` (for example STRING's combined
  score ÷ 1000 tops out at 0.999).
- **Invalid input is rejected, never silently fixed.** Non-numeric, missing,
  out-of-range (`≤ 0` or `≥ 1`) weights, lines with fewer than three fields, or
  the same pair listed twice with different weights are rejected **with the
  offending line numbers** shown in a readable error block. Node identifiers are
  kept verbatim (`007` stays `007`, never rewritten to `7`).
- **Accepted and reported:** a header row (detected automatically), `#` comment
  lines, self-loops, and repeated identical pairs (the last two are noted, not
  errors).

Full format rules and how to threshold with pandas/awk:
[Integration → Edge-list format](INTEGRATION.md#edge-list-format).

---

## Tool reference

Every control in the app, grouped by where it lives.

### The workflow rail

The slim icon rail on the left switches the big side panel between the stages:

| Icon | Opens | What it's for |
|---|---|---|
| Build | **Build network** | Paste/generate the edge list and run the analysis. |
| Results | **Results table** | The scored edges and nodes as a sortable, filterable table. |
| Export | **Export** | Download tables, a figure, or hand off to GeneTerrain. |
| Tidy | **Tidy layout** | Re-runs the force-directed layout to untangle the map. |
| Commands | **Commands** | Shows, ranks and routes by typed commands. |

### Build network

- **Paste box** — your weighted edge list (TSV / CSV / whitespace). See the
  [data contract](#the-data-contract-read-this-before-you-paste).
- **Random** / **Scale-free** — generate a demo network when you just want to
  try the app. (Generated weights stay within `0.001–0.999` so they're always
  valid.)
- **Project label** — an optional name/folder that rides along with exports.
- **Methods & citations** — opens the [in-app explainer](#methods--citations-dialog).
- **Run analysis** — scores the network and draws the map. Rejected input is
  shown as a line-numbered error here instead of a map.

### The map (canvas)

The central visualization. Nodes are molecules; links are scored edges.

- **Pan** — drag the background. **Zoom** — scroll, or the **+ / −** buttons.
- **Select** — click a node or edge to highlight it and open
  [Selection details](#selection-details).
- **⚙ settings** — per-map display options.
- **⛶ fullscreen** — expands the map to fill the window.
- The header badge shows **"N / M nodes, X / Y edges shown"** — how much of the
  network is visible after culling (see the Top N / Top % / ≥ score controls).

### Edge size panel

Controls what the **edges** encode and which ones are drawn. "Edge size" means
the visual weight (color + width) of each link.

- **Edge metric** — the score that drives edge appearance:
  - **Raw** — the input interaction probability (always available).
  - **WIPER1** — original WIPER in-path edge ranking.
  - **WIPER2** — SPINNER's path-aware extension (shortest-path flow).
- **Edge value** (for WIPER metrics) — which number to show:
  - **UFC** — the WIPER ranking score (the engine's `ufc` value).
  - **W** — the final probabilistic weight the engine produced.
- **Edge scale** — **Linear** or **Log₂** (log compresses a long tail so mid-range
  edges stay visible).
- **Edge culling** — how many edges to draw: **All**, **Top N**, **Top %**, or
  **≥ score** (a threshold on the selected metric). Culling is a *view* filter;
  it never changes the analysis.

If an engine was not computed for the network, the view falls back to the
labelled **Raw** metric with a notice — a missing score is shown as missing,
never replaced by the raw weight.

### Node size panel

Controls how **node size** (WINNER) is mapped and which nodes are drawn.

- **Node scale** — **Linear** or **Log₂**.
- **Node sizing** — **Relative** (sizes spread across the range in this network)
  or **Absolute** (sizes on a fixed scale, comparable between networks).
- **Min / Max radius** and **Ratio** — the smallest and largest node radius and
  the largest-to-smallest size ratio, so you can tune readability.
- **Node culling** — **All**, **Top N**, **Top %**, or **≥ score**, same as edges.

### Layout

How the map is arranged:

- **DEMA** — the lab's quantitative Distance-bounded Energy-field Minimization
  layout (Weng et al. 2022).
- **Force** — standard force-directed layout.
- **Organic** — an alternative organic arrangement.

**Tidy layout** (in the rail) re-runs the force simulation to settle the graph.

### Search

The search box (top of the map) finds a node or edge by name as you type; pick a
result to select and center it. Placeholder: *"Search SDD SPINNER."*

### Directions (route planning)

Trace a path between two molecules along **scored** edges.

- **Starting node** / **Destination node** — pick the endpoints (with a **swap**
  button).
- **Path scoring** — which metric the route optimizes over.
  - **Hops**: the fewest steps.
  - **Raw**: the highest product of the edges' weights, which are probabilities.
  - **W1**, **W2**: the highest product of the edges' *strengths*. A strength is
    the edge's WIPER1 or WIPER2 weight (**W**) as a share of the largest in this
    network, so the strongest edge has 1. It is not a probability, and strengths
    of two networks don't compare.
- A strong route can have more steps than the shortest one. Of two equally strong
  routes you get the one with fewer steps.
- The route is computed over edges that have a positive value in the selected
  mode. Edges with **no** value in that mode are **not** traversable — SPINNER
  never assigns a fallback probability to make a scoreless edge routable.

### Selection details

When you select a node or edge, **"Show selection details"** opens a panel with
its full scored record — degree and WINNER values for a node; Raw / WIPER1 /
WIPER2 values (and path-flow fields) for an edge. Missing values are shown as
missing.

### Results table

A sortable, filterable table of everything scored.

- **Edges / Nodes** tabs.
- **Filter rows** — free-text filter.
- Expand (**⤢**) / collapse (**⌄**) the panel; sort by any column.

This is the exact, exportable data behind the map.

### Commands

A box for typed commands, such as *"top 10 WIPER2 edges"*, *"plan trip A to F"*
or *"rank the nodes of this network"*. It has no AI, and what you type stays in
SPINNER.

Developers who run SPINNER on their own computer can run its agent service beside
it (`run.sh`). Free-form requests then go to that service. SPINNER on the web never
connects to one.

### Export

- **Tables** — **CSV**, **Excel**, **Markdown**, or **Word**, for edges and/or
  nodes.
- **Export figure** — opens a dialog for a publication-quality image:
  - **Format** — **PNG** (1× / 2× / 4×) or vector **SVG**.
  - **Background** — white or transparent.
  - **Title** — an optional caption line.
  - **Include legends & caption** — bakes in the node-size (WINNER) and edge
    (selected metric) legends plus a provenance footer (engine versions +
    iterations + date) and the WIPER/WINNER citation. The figure fits the whole
    network (culling off), and your live view is restored unchanged afterward.
- **Open in GeneTerrain** — hands the current **WINNER node scores** to the
  separate GeneTerrain app to rank drug targets; see
  [Integration → GeneTerrain handoff](INTEGRATION.md#3-hand-off-to-geneterrain-drug-target-map).

### Methods & citations dialog

The **ⓘ** button in the header (and the **Methods & citations** link under the
input) opens **"How SPINNER works"**: the Build → Score → Explore → Export flow,
one line each on WIPER1 / WIPER2 / WINNER / DEMA, the weight rule, and the paper
DOIs.

### Version pill & What's new

The **version pill** in the header (e.g. `v1.149`) shows the running version;
hover for the release date. Click it to open **What's new** — the recent
releases with their dates and notes, linking to the full
[CHANGELOG](../CHANGELOG.md).

---

## Concepts

- **Network / graph.** Nodes (molecules) joined by edges (interactions).
- **Edge weight = interaction probability.** A number in `(0, 1)`; higher means a
  more confident interaction. This is the single most important input idea — see
  the [data contract](#the-data-contract-read-this-before-you-paste).
- **Edge ranking (WIPER).** Not every interaction is equally important to how the
  network carries signal. WIPER ranks edges by the traffic they carry along
  weighted shortest paths. **WIPER2** extends this to be path-aware (shortest-path
  flow), which is SPINNER's default edge metric.
- **Node prioritization (WINNER).** WINNER scores each node by propagating
  importance through the weighted network (a restart-propagation method), so
  well-connected, high-leverage molecules score higher. SPINNER uses this score
  to size nodes.
- **Layout (DEMA).** A network has no inherent coordinates; a layout assigns
  them. DEMA places nodes by minimizing a distance-bounded energy field so the
  drawing reflects structure.
- **Culling is a view, not a filter on the analysis.** Top N / Top % / ≥ score
  change what's *drawn*, not what was *scored*. The full result is always in the
  Results table and the exports.
- **Thresholding is the analyst's job.** SPINNER scores what you give it; you
  decide the confidence cut-off on your PPI data beforehand and report it.

For the full pipeline and the algorithms, see [Methods](METHODS.md) and the
[papers](#references).

---

## What the scores mean

| Score | Applies to | In the app | Meaning |
|---|---|---|---|
| **Raw weight** | edge | Edge metric → Raw | The input interaction probability, `0 < w < 1`. |
| **WIPER1** | edge | Edge metric → WIPER1 | Original WIPER in-path edge ranking. |
| **WIPER2** | edge | Edge metric → WIPER2 | Path-aware edge ranking (shortest-path flow). SPINNER's default. |
| **UFC** | edge | Edge value → UFC | The engine's ranking score for the edge. |
| **W** | edge | Edge value → W | The engine's final probabilistic weight for the edge. |
| **WINNER** | node | Node size | Node importance by restart propagation; sets node size. |
| **Weighted degree** | node | Selection / table | Sum of a node's incident edge weights. |
| **Rank** | edge / node | table | Competition rank by the selected score. |

Two WIPER2 nuances worth knowing when reading ranks:

- **Path load** and **co-path degree** describe how much shortest-path flow an
  edge carries and with how many other edges it shares those paths.
- An edge flagged **`comparable: false`** carries flow but shares no shortest
  path with any other edge, so WIPER2 keeps its path load as its score (a
  different scale) — its WIPER2 rank is not directly comparable to the rest. See
  [Scientific integrity](#scientific-integrity).

Every term here is defined in the [Glossary](GLOSSARY.md).

---

## Scientific integrity

SPINNER's integration layer is built to never mislead:

- **No fabricated scores.** If an engine can't compute a value (e.g. a dense or
  heavily tied-weight graph), that value is shown as **missing** — never replaced
  by the raw weight or an invented number. The view and the API both state what
  was and wasn't computed.
- **Input is validated, not coerced.** Bad lines are rejected with their line
  numbers rather than silently turned into zeros or clipped.
- **Reproducibility.** Exports and the API carry a provenance record (engine
  versions and every parameter) so a result can be reproduced.

Known engine-level limitations (WIPER2 ranking scale on isolated bridges,
near-unit weights, WIPER p-value branches) are documented — not hidden — in
[Methods → Known limitations](METHODS.md#known-limitations-wiper-engine-not-changed-here)
and [`SCIENTIFIC_INTEGRITY_REPORT.md`](SCIENTIFIC_INTEGRITY_REPORT.md).

---

## Run it locally

```bash
pip install -e .
spinner-web --host 127.0.0.1 --port 8765
```

Then open <http://127.0.0.1:8765>. The same page, engines, and `/api/analyze`
endpoint run locally. See [Integration](INTEGRATION.md) for the API and
deep-linking, and [`DEPLOY.md`](../DEPLOY.md) for hosting.

---

## References

SPINNER coordinates three published AIMED Lab methods. If you use SPINNER (or
these methods or their outputs) in published work, cite the papers — it's a
condition of the [license](../LICENSE).

- **WIPER** — Yue Z, Nguyen T, Zhang E, Zhang J, Chen JY. *WIPER: Weighted
  in-Path Edge Ranking for biomolecular association networks.* Quant Biol.
  2019;7(4):313–326. [doi:10.1007/s40484-019-0180-y](https://doi.org/10.1007/s40484-019-0180-y)
- **WINNER** — Nguyen T, Yue Z, Slominski R, Welner R, Zhang J, Chen JY.
  *WINNER: A network biology tool for biomolecular characterization and
  prioritization.* Front Big Data. 2022;5:1016606.
  [doi:10.3389/fdata.2022.1016606](https://doi.org/10.3389/fdata.2022.1016606)
- **DEMA** — Weng et al. *DEMA: a distance-bounded energy-field minimization
  algorithm to model and layout biomolecular networks.* Bioinformatics. 2022.
  [doi:10.1093/bioinformatics/btac261](https://doi.org/10.1093/bioinformatics/btac261)

SPINNER itself is unpublished — cite it as software via
[`CITATION.cff`](../CITATION.cff). Lab tool docs:
<https://aimed-lab.github.io/docs/>.
