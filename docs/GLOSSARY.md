# SPINNER glossary

Plain-language definitions of every term used in the app, the
[User guide](USER_GUIDE.md), [Methods](METHODS.md), and the
[Integration guide](INTEGRATION.md). Alphabetical.

### Absolute sizing
A node-size mode that maps WINNER scores onto a **fixed** scale, so node sizes
are comparable across different networks. Contrast **Relative sizing**.

### Co-path degree (`coPathDegree`)
For a WIPER2 edge, the number of other edges with which it shares at least one
shortest path. An edge with co-path degree 0 shares no shortest path with any
other edge (see **`comparable`**).

### `comparable` (flag)
A WIPER2 per-edge flag. `comparable: false` marks an edge that carries
shortest-path flow but shares no shortest path with any other edge (co-path
degree 0). WIPER2 keeps its **path load** as its score, on a different scale from
the rest, so its WIPER2 **rank** is not directly comparable to other edges. The
score is reported exactly as the engine returns it.

### Culling
A **view** filter that limits how many nodes or edges are *drawn* — **All**,
**Top N**, **Top %**, or **≥ score** on the selected metric. Culling never
changes the analysis or the exported data.

### Deep link
A URL that carries a network into SPINNER so it loads and analyzes on boot
(`#data=`, `#edges=`, `#text=`, or `?edges=<url>`). See
[Integration](INTEGRATION.md#1-deep-link-the-explorer).

### Degree
The number of edges incident to a node.

### DEMA
*Distance-bounded Energy-field Minimization Algorithm* — the lab's quantitative
network **layout** method (Weng et al. 2022). One of three layout choices
(DEMA / Force / Organic).

### Edge
A link between two nodes, representing an interaction. Carries a **weight**
(interaction probability) and, after scoring, WIPER1 / WIPER2 values.

### Edge list
The input format: rows of `node1  node2  weight`, tab/comma/whitespace
delimited. The unit of data SPINNER works with.

### Force (layout)
A standard force-directed graph layout: nodes repel, edges pull, the graph
settles into a readable shape. **Tidy layout** re-runs it.

### GeneTerrain
A separate AIMED Lab app (GTKM) for gene-expression / attribution scoring.
SPINNER's **Export → Open in GeneTerrain** hands it the WINNER node scores; see
[Integration](INTEGRATION.md#3-hand-off-to-geneterrain-drug-target-map).

### Interaction probability
The meaning of an edge **weight**: the probability that the two molecules
interact, **strictly between 0 and 1** (`0 < w < 1`). 0 means no interaction
(not part of the network); exactly 1 is not a valid probability and is rejected.

### Iterations
The cap on WIPER/WINNER propagation iterations (default 80). Set via the Build
panel, `#data=`, or the API.

### Linear / Log₂ (scale)
How a score is mapped to a visual size. **Linear** is proportional; **Log₂**
compresses a long tail so mid-range values stay visible. Available for both edge
and node sizing.

### Node
A molecule (e.g. a protein or gene) in the network. Sized on the map by its
**WINNER** score.

### Novel edge (extended / `includeNovel`)
A candidate edge proposed by WIPER1 that was **not** in the input network
(`extended: true`). Off by default; enable with `includeNovel` / `?novel=1`.

### Path load (`pathLoad`)
For a WIPER2 edge, the amount of weighted shortest-path flow routed through it —
the basis of its path-aware ranking.

### PPI data
Protein–protein interaction data: the typical source of a SPINNER network.
Threshold it by confidence **before** analysis (see **Thresholding**).

### Provenance (`summary.provenance`)
A record saved with every result and figure: engine versions and every
parameter used (σ, iterations, tie tolerance, path cap, …), so a result can be
reproduced.

### Rank
The competition rank of an edge or node by a selected score (1 = highest).

### Raw weight (`rawWeight`)
The input interaction probability of an edge, shown unchanged. Always available,
even when an engine score is not.

### Relative sizing
A node-size mode that spreads sizes across the range **within the current
network** for maximum contrast. Contrast **Absolute sizing**.

### Self-loop
An edge from a node to itself. Accepted and reported (in `summary.input`), not
an error.

### Thresholding
Filtering your PPI data by a confidence cut-off (e.g. keep `w ≥ 0.5`) **before**
sending it to SPINNER. The analyst's choice; report it with your study. SPINNER
does not threshold for you.

### Tidy layout
A rail action that re-runs the force-directed layout to untangle the current map.

### UFC
The WIPER ranking **score** an edge receives (the engine's `ufc` field, as
opposed to its weight). Choose **Edge value → UFC** to display it.
Contrast **W**.

### W (final weight)
The WIPER engine's final **weight** for an edge (as opposed to its UFC ranking
score). Unlike the weight you put in, it is not a probability: most values are
above 1, and they compare only within one network. The trip planner uses it as a
share of the network's largest. Choose **Edge value → W** to display it.

### Weighted degree (`weightedDegree`)
The sum of the weights of a node's incident edges. An input to WINNER.

### WINNER
The engine that **prioritizes nodes** by restart propagation through the weighted
network (Nguyen et al. 2022). Its score sets node size on the map.

### WIPER1
The original **WIPER** edge-ranking engine: ranks edges by weighted in-path
traversal (Yue et al. 2019). Selectable as an edge metric.

### WIPER2
SPINNER's **path-aware** extension of WIPER: ranks edges by the shortest-path
flow they carry. The default edge metric. Adds `pathLoad`, `coPathDegree`, and
the `comparable` flag.

### `?edges=` / `#edges=` / `#text=` / `#data=`
Deep-link transports. `?edges=<url>` fetches a hosted edge list; `#text=`,
`#edges=`, and `#data=` embed the data (and, for `#data=`, parameters) in the URL
fragment so nothing is sent to the server. See
[Integration](INTEGRATION.md#1-deep-link-the-explorer).

---

See also: [User guide](USER_GUIDE.md) · [Methods & data contract](METHODS.md) ·
[Integration & API](INTEGRATION.md) ·
[Scientific integrity report](SCIENTIFIC_INTEGRITY_REPORT.md).
