<!-- Hugging Face Spaces metadata (Docker SDK). Ignored by GitHub/Render. -->
---
title: SPINNER
emoji: 🌀
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

# network SPINNER

**Seeded Protein Interaction Network Neighborhood Expansion and Ranking**

SPINNER is an interactive local web application for constructing, refining, ranking, and exporting protein interaction networks. It provides a visual workbench around WIPER1/WIPER2 edge-ranking algorithms and real WINNER node scoring.

The algorithm implementation lives in [`aimed-lab/WIPER`](https://github.com/aimed-lab/WIPER). This repository is the separate application layer.
Node scoring is provided by [`aimed-lab/WINNER`](https://github.com/aimed-lab/WINNER).
The default network layout follows the DEMA distance-bounded energy-field
style from [`aimed-lab/DEMA`](https://github.com/aimed-lab/DEMA), with local
force-directed and organic alternatives in the browser.

## Quick start

**Try it now — no install:** **<https://spinner.aimed-lab.org>**. A demo
network loads on first paint; replace it with your own edge list and press
analyze.

**Run it locally:**

```bash
python -m pip install -e .
spinner-web --host 127.0.0.1 --port 8765     # then open http://127.0.0.1:8765
```

**Use it in three steps:**

1. **Paste an edge list** (`node1  node2  weight`, tab/comma/space-delimited)
   or load a built-in demo. Weights are interaction probabilities, strictly
   `0 < weight < 1` — see [Input format](#input-format).
2. **Score and explore** — pick an edge metric (WIPER1 / WIPER2) and node sizing
   (WINNER); pan, zoom, search, and route through the map-style explorer.
3. **Export** — a publication-quality figure (PNG / SVG, with legends and a
   provenance + citation caption) or the tables (TSV / Word / Excel / Notion)
   from the toolbar.

Prefer a headless call? `POST /api/analyze` returns the scores as JSON — see
[Call the scoring API](#2-call-the-scoring-api-headless).

**Full documentation** is in [`docs/`](docs/): the
[User guide](docs/USER_GUIDE.md) (every tool, concept, and step), the
[Glossary](docs/GLOSSARY.md) (definitions), [Methods](docs/METHODS.md) (the
science and data contract), and the [Integration & API guide](docs/INTEGRATION.md).

## Features

### Build & score
- Paste or upload tab/comma/whitespace-delimited weighted edge lists.
- Generate Random or scale-free synthetic networks one click; default scale-free graph (34 nodes, 78 edges, w ∈ [0.10, 0.95]) loads on first paint.
- Score edges with WIPER1 or WIPER2 (with optional WIPER1 novel-edge expansion) and nodes with the real WINNER Python package.
- Honor the **Iterations** input as a hard cap on the force layout — no ticks skipped.

### Map-first network explorer
- Google-Maps-style canvas: floating search box top-left, gear + fullscreen top-right, `+ / −` zoom stack bottom-right.
- Gridded SVG canvas (20 px fine, 100 px major) that pans and zooms with the graph in both light and dark themes.
- Status badge reports `nodes shown / total · edges shown / total`.
- Force-directed layout reworked for short, balanced edges — weight-scaled springs, soft 1/r² repulsion scaled by node radii, hard collision boost; **Tidy** (left nav) wipes positions and re-runs the simulation.
- DEMA, force-directed, and organic layouts selectable from the settings popover.
- Edges connected to off-canvas nodes stay visible during pan/zoom (`overflow: visible`).

### Search & selection
- Map-style search highlights matched nodes/edges with a glow + soft pulse and dims the rest of the network to ~15 %.
- Selection details panel and "Show selection details" pill stay collapsed until the user clicks a node, edge, or search result; details render only the active edge-score metric (Raw / WIPER1 / WIPER2 × UFC / W).

### Directions & route planning
- Maps-style directions card slides down from beneath the search bar with **Hops · Raw · W1 · W2** mode tabs (blue underline on active mode).
- From / to inputs flank a vertical rail (origin dot → dotted line → destination square) with a circular swap button; routes auto-compute as inputs change.
- Raw weights are probabilities and WIPER weights count as a share of the network's largest; both are −log-converted for path-cost summation; selected route highlights in red, with non-route edges, nodes, and labels dimmed.
- The viewport auto-fits the highlighted path within the unobstructed right side of the canvas.

### Network display settings
- Settings popover with: layout (DEMA / Force / Organic); edge score (Raw / WIPER1 / WIPER2 × UFC / W × Linear / Log₂); edges shown (All / Top N / Top % / ≥ score); nodes shown (same); node radius (Linear / Log₂ × Relative / Absolute, plus min / max / × fold).
- Edge widths span an ≈ 11 × ratio with a `t^1.5` curve so weak ties stay as hairlines and strong ties read clearly.
- Log-scaled WINNER node sizing keeps visible node circles separated; click any node to preview its original-scale circle.

### Commands
- Right-side slide-over drawer opened from the **Commands** nav item; scrim, Esc, and the × button all close it.
- Composer (`⌘ ⏎ to send`) for typed commands: showing, ranking and routing. Only a SPINNER on your own computer also sends free-form requests to an agent service, and only to one on that computer.

### Results & export
- Sticky-header results tables with **Edges** / **Nodes** tabs, monospace numerals, row filter, and a left indigo bar on the selected row.
- Export to TSV (shown network, edge table, node table), SVG visualization, Geneterrain, Notion (.md), Word-ready (.doc), and Excel-readable (.xls).

### Scientific integrity
- Every score shown comes from the real WIPER1 / WIPER2 / WINNER engines, passed through unmodified. A missing score is shown as missing, never replaced by the raw weight. If the backend is unreachable or rejects a request, the explorer shows the error and clears old results; it never invents scores.
- Edge lists are validated, not coerced: non-numeric or out-of-range weights, missing columns and conflicting duplicate pairs are rejected with line numbers. Node IDs are kept verbatim.
- Engine failures are reported with their real cause and nothing is substituted. Each response records engine versions and parameters (`summary.provenance`).
- WIPER2 edges that carry path flow but share no shortest path with another edge are flagged `comparable: false`. See [`docs/SCIENTIFIC_INTEGRITY_REPORT.md`](docs/SCIENTIFIC_INTEGRITY_REPORT.md).

See [`CHANGELOG.md`](CHANGELOG.md) for the full release notes.

## How SPINNER Uses WINNER and WIPER

SPINNER is the integration layer. It does not replace WINNER or WIPER; it
coordinates them in one exploratory network workbench.

### WINNER Node Scoring

WINNER ranks genes or proteins in a weighted protein-protein-interaction graph.
Given a node list and weighted interactions, WINNER builds a weighted
undirected adjacency matrix, computes an initial node score based on weighted
degree, and then runs a restart-style network propagation process. Nodes with
large final WINNER scores are strongly supported by their local network
neighborhood and by paths through high-confidence interactions.

SPINNER imports the real WINNER Python package for node scoring. The network
plot uses the final WINNER score to size nodes, while the node table exposes
initial and final WINNER values so users can see how much propagation changed
each node's rank.

> WINNER is published as Nguyen T, Yue Z, Slominski R, Welner R, Zhang J, Chen JY.
> *WINNER: A network biology tool for biomolecular characterization and prioritization.*
> Front Big Data. 2022;5:1016606.
> [doi:10.3389/fdata.2022.1016606](https://doi.org/10.3389/fdata.2022.1016606)

### WIPER1 Edge Scoring

WIPER1 implements the published Weighted In-Path Edge Ranking idea. It first
computes optimal weighted paths between nodes, converts those node-to-node
relationships into an edge-to-edge traversal graph, initializes edge weights
from local edge-network support, and diffuses scores over that edge graph.
SPINNER uses WIPER1 when users want behavior close to the original WIPER
formulation, including optional novel edge expansion.

> WIPER is published as Yue Z, Nguyen T, Zhang E, Zhang J, Chen JY.
> *WIPER: Weighted in-Path Edge Ranking for biomolecular association networks.*
> Quant Biol. 2019;7(4):313–326.
> [doi:10.1007/s40484-019-0180-y](https://doi.org/10.1007/s40484-019-0180-y)

### WIPER2 Edge Scoring

WIPER2 is SPINNER's path-aware edge-ranking option. Instead of only asking
whether two edges are near each other in an optimal-path matrix, WIPER2 asks
which edges are actually traversed by shortest weighted paths. It builds an
edge-by-path credit matrix, converts that into an edge co-path graph, and runs
WINNER-like restart propagation over edges rather than nodes.

WIPER2 is the default SPINNER edge view because it is usually easier to
interpret for backbone discovery: high-ranking edges are those that carry
more optimal-path flow, bridge high-confidence neighborhoods, or repeatedly
appear in path-supported explanations.

WIPER2 is a SPINNER path-aware extension of the WIPER idea (cite the WIPER
paper above). Its current scientific caveats — the barbell co-path-degree-0
ranking scale, failures on weights within ~1e-12 of 1, and the p-value branch —
are recorded in [`docs/METHODS.md`](docs/METHODS.md#known-limitations) and
[`docs/SCIENTIFIC_INTEGRITY_REPORT.md`](docs/SCIENTIFIC_INTEGRITY_REPORT.md).

## Run Locally

```bash
python -m pip install -e .
spinner-web --host 127.0.0.1 --port 8765
```

Then open `http://127.0.0.1:8765`.

For development against a local WIPER checkout, install WIPER first from its `python/` directory:

```bash
python -m pip install -e ../WIPER/python
python -m pip install -e .
```

## Input Format

SPINNER expects a tab, comma, or whitespace-delimited edge list. The first two columns are node identifiers and the third column is the interaction probability, strictly between 0 and 1 (`0 < weight < 1`; 0 and 1 are not valid). Invalid lines are rejected with their line numbers rather than coerced; see [`docs/INTEGRATION.md`](docs/INTEGRATION.md#edge-list-format).

A weight of 0 means no probability of interaction. Apply a confidence threshold to your PPI data before analysis (for example, keep edges with weight ≥ 0.5) and report the threshold you used; SPINNER does not filter edges itself. See [Prepare the network](docs/INTEGRATION.md#prepare-the-network-apply-a-confidence-threshold-first).

```tsv
node1 node2 weight
A     B     0.92
B     C     0.88
```

## Integrating SPINNER into another application

A third-party tool can hand SPINNER a network and let users explore it, or
score a network headlessly. There are two integration surfaces. See
[`docs/INTEGRATION.md`](docs/INTEGRATION.md) for the full reference, copy-paste
snippets, and the complete response schema.

### 1. Deep-link the explorer (visual handoff)

Open SPINNER's URL with the data attached and it loads + analyzes on boot,
falling back to the demo network if nothing is supplied. Precedence: an
embedded hash payload wins, then `?edges=<url>`, then the demo.

| Transport | When to use | Example |
| --- | --- | --- |
| `?edges=<url>` | Data is hosted somewhere SPINNER can fetch (CORS-enabled) | `…/?edges=https://host/net.tsv` |
| `#edges=<base64 TSV>` | Self-contained link, no hosting | `…/#edges=QQlCCTAuOQo…` |
| `#text=<URI-encoded TSV>` | Small inline graphs | `…/#text=A%09B%090.9%0A…` |
| `#data=<base64 JSON>` | Inline graph **plus** parameters | `…/#data=eyJ0ZXh0Ijoi…` |

Optional query parameters work alongside any transport: `?title=<label>`
(sets the tab title), `?iterations=<n>`, `?novel=1` (include WIPER1 novel
edges). A failed `?edges=` fetch falls back to the demo with a chat notice.

The `#data=` JSON payload accepts: `text` (required, the edge list),
`iterations`, `includeNovel`, `device`, `projectName`, `projectFolder`.

```js
// Build a self-contained deep-link from an in-memory edge list
const tsv = "A\tB\t0.92\nB\tC\t0.88";
const b64 = btoa(unescape(encodeURIComponent(tsv)));   // UTF-8 safe
const url = `http://127.0.0.1:8765/#edges=${b64}&` +
            new URLSearchParams({ title: "My study", iterations: "80" });
window.open(url, "_blank");
```

### Embed in an iframe and push data with `postMessage`

```js
const frame = document.getElementById("spinner");          // <iframe src="http://127.0.0.1:8765">
frame.contentWindow.postMessage({
  type: "spinner:load",
  text: "A\tB\t0.92\nB\tC\t0.88",
  iterations: 80,
  includeNovel: false,
}, "*");
window.addEventListener("message", (e) => {
  if (e.data?.type === "spinner:loaded") console.log("loaded:", e.data.ok);
});
```

### 2. Call the scoring API (headless)

`POST /api/analyze` runs WIPER1, WIPER2, and WINNER and returns JSON — no UI.
All responses send `Access-Control-Allow-Origin: *`, so browser clients can
call it cross-origin.

```bash
curl -s http://127.0.0.1:8765/api/analyze \
  -H 'Content-Type: application/json' \
  -d '{"text":"A\tB\t0.92\nB\tC\t0.88","iterations":80}'
```

Request body: `text` (required), `iterations` (default 80), `includeNovel`
(default false), `device` (default `"cpu"`), `maxPathsPerPair` (default 1024).
The response has `nodes`, `edges`, and a `summary` carrying
`wiper1Available` / `wiper2Available` / `winnerAvailable` flags and, on dense
graphs where an engine is skipped, a `summary.warnings` array — the request
still returns `200` with raw edges plus whatever scored. Full schema in
[`docs/INTEGRATION.md`](docs/INTEGRATION.md).

## Citation & References

If you use SPINNER in your research, please cite the methods it builds on. There
is no separate SPINNER publication yet; cite SPINNER as software (this
repository) together with the WIPER and WINNER papers.

**Edge ranking — WIPER (and the WIPER2 path-aware extension):**
> Yue Z, Nguyen T, Zhang E, Zhang J, Chen JY. *WIPER: Weighted in-Path Edge
> Ranking for biomolecular association networks.* Quantitative Biology.
> 2019;7(4):313–326. [doi:10.1007/s40484-019-0180-y](https://doi.org/10.1007/s40484-019-0180-y)
> · [PubMed 38525413](https://pubmed.ncbi.nlm.nih.gov/38525413/)

**Node prioritization — WINNER:**
> Nguyen T, Yue Z, Slominski R, Welner R, Zhang J, Chen JY. *WINNER: A network
> biology tool for biomolecular characterization and prioritization.* Frontiers
> in Big Data. 2022;5:1016606. [doi:10.3389/fdata.2022.1016606](https://doi.org/10.3389/fdata.2022.1016606)
> · [PMC9672476](https://pmc.ncbi.nlm.nih.gov/articles/PMC9672476/)

**Network layout — DEMA** (the "DEMA" layout option):
> Weng Z, Yue Z, Zhu Y, Chen JY. *DEMA: a distance-bounded energy-field
> minimization algorithm to model and layout biomolecular networks with
> quantitative features.* Bioinformatics. 2022;38(Suppl 1):i359–i368.
> [doi:10.1093/bioinformatics/btac261](https://doi.org/10.1093/bioinformatics/btac261)

Source and docs: [`aimed-lab/WIPER`](https://github.com/aimed-lab/WIPER),
[`aimed-lab/WINNER`](https://github.com/aimed-lab/WINNER),
and the lab's tool docs at <https://aimed-lab.github.io/docs/>.
A machine-readable citation is in [`CITATION.cff`](CITATION.cff).

## License

SPINNER is licensed under the **[PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0)**
(SPDX: `PolyForm-Noncommercial-1.0.0`), Copyright © 2026 Jake Y. Chen. It is free
for any **non-commercial** purpose — research, education, evaluation, and
academic use. **Commercial use requires a separate written license** from the
copyright holder. See [`LICENSE`](LICENSE).

**Required attribution and citation.** Any publication, presentation, or other
public work that uses SPINNER or results derived from it must acknowledge SPINNER
and cite the WIPER and WINNER papers (see [Citation & References](#citation--references)).
This is a condition of the license (the `Required Notice:` lines in [`LICENSE`](LICENSE))
and a machine-readable record is in [`CITATION.cff`](CITATION.cff).
