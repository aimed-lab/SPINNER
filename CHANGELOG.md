# Changelog

## 1.157 - 2027-01-02

Small strengths on a trip are readable.

- **Trips through a large network** showed a total of 0.000, because the strengths of many steps
  multiply to a small number. It now reads, for example, 2.3e-7. Routes stay as they were.

## 1.156 - 2027-01-02

Trips follow the strong interactions.

- **Directions by W1 and W2 follow the scores.** By W1 you got the route with the fewest steps,
  whatever the scores; by W2 mostly so, among the edges W2 gives a weight. A WIPER weight is an
  amount of traffic and mostly above 1, but the planner read it as a probability and cut it off
  at 1, so most edges looked alike. It now takes each weight as a share of the largest in your
  network. A route can have more steps than before, along stronger edges.
- **Clearer numbers.** In W1 and W2 each step shows its strength (1 is the network's strongest
  edge) and its WIPER weight, no longer a "p". Of two equally strong routes you get the shorter.
- Hops and Raw give the same routes as before, and no score or rank changes.

## 1.155 - 2027-01-02

SPINNER learns to answer AI tools. Nothing on this page changes.

- **An address for SDD's connector.** An AI tool that someone connected to SDD Console can
  send SPINNER a network and get the WIPER1, WIPER2 and WINNER ranks back, find a route in it
  and read the guides. The ranks are the ones this page gives. It is being tried out first
  and isn't open to everyone yet.
- Only SDD Console can call it, for people SPINNER is open to. It keeps no network.

## 1.154 - 2026-12-27

Readable labels on crowded networks.

- **Labels no longer overlap into noise.** The map now labels only the most
  prominent nodes in view (ranked by node size / WINNER) — **25** by default —
  instead of printing every node's full name. The rest stay on the canvas and
  fully interactive, just without a label.
- **Long names are shortened** to 28 characters with an ellipsis. The complete
  name is always on hover: the node's tooltip and the label's own title.
- **New Settings → Labels controls:** turn labels on/off, set how many to show
  (`0` = all), and set the maximum length (`0` = don't shorten). Nodes you're
  acting on — selected, a search match, or on a planned route — are always
  labeled, over and above the limit.

## 1.153 - 2026-12-27

Small text is easier to read.

- **Clearer labels.** Small labels and hints have more contrast, in the light and the dark
  look.
- **Clearer buttons in the dark look.** "Generate synthetic network", "Run analysis" and the
  other filled buttons have a deeper blue behind their white text.

## 1.152 - 2026-12-27

What you type in SPINNER stays in SPINNER.

- **Commands**, formerly "Assistant", takes typed commands: show, rank and route. On the
  web it has no AI and no longer tries to reach one.
- Rankings in that box are lists again, one line each, and "top 10 WIPER2 edges" no longer
  changes the network generator.
- **Safer links.** A link could make SPINNER send the network on screen to another
  address. SPINNER on the web now ignores and forgets such an address. On a developer's
  own computer, only an agent service on that same computer is used.

## 1.151 - 2026-12-27

The same name everywhere.

- The page title and the logo say **SDD SPINNER**, the name SPINNER has in the other
  SmartDrugDiscovery apps. The method keeps its name, network SPINNER.
- The account button at the top right opens your account in SDD Console. Before, it
  showed the same initials to everyone and did nothing.

## 1.150 - 2026-12-27

Limits for visitors are SmartDrugDiscovery's, the same on every SDD site.

- **One rule, kept in SDD Console.** SPINNER no longer has a request limit of its
  own (`SPINNER_RATE_LIMIT` is gone). `api/analyze.py` reads what a visitor may ask
  in an hour, a day, a week and a month from SDD Console every hour, and keeps the
  last answer while the console is away (`src/spinner/sdd_network.py`).
- **Always counted.** When the shared store is missing or fails, each copy of the
  function counts by itself. Before, there was no limit then.
- An admin can pause SPINNER in SDD Console; the API then answers `503`.
- Visitors' addresses are no longer stored, only a keyed hash of them.
- Developer API keys work as before.

## 1.149 - 2026-12-23

In-app version and "What's new".

- **Version pill.** The current version and release date now show in the header
  (`v1.149`); hover for the date. Previously the version was only in exported
  figure captions and the API `summary.provenance`.
- **"What's new" dialog.** Clicking the version pill opens a dialog listing the
  recent releases with their dates and notes, and links to the full
  `CHANGELOG.md`. It is generated from `CHANGELOG.md` (the single source of
  truth) into `src/spinner/web/whatsnew.json` by `scripts/gen_whatsnew.py` — run
  that script after editing the changelog.
- Licensing note: SPINNER is now under the standard **PolyForm Noncommercial
  License 1.0.0**; any public work that uses it must cite the WIPER and WINNER
  papers (a `Required Notice:` in `LICENSE`).

## 1.148 - 2026-12-20

Clarity, publication-quality figures, and references to the original papers.

- **Easier to follow.** The edge-list input now states the data contract up
  front (weights are interaction probabilities, `0 < w < 1`; threshold PPI data
  before analysis). Rejected input is shown in a legible, line-numbered error
  block instead of a single run-on status line. A new **Methods & citations**
  dialog (ⓘ in the header, and a link under the input) explains the
  Build→Score→Explore→Export flow, WIPER1 / WIPER2 / WINNER / DEMA in one line
  each, the weight rule, and the paper DOIs.
- **Publication-quality figure export.** "Export figure" now opens a dialog:
  PNG (1×/2×/4×) or vector SVG, white or transparent background, and an optional
  title. The figure is self-contained — it fits the whole network (culling off),
  bakes in the node-size (WINNER) and edge (selected metric) legends, and adds a
  caption footer with provenance (engine versions + iterations + date) and the
  WIPER/WINNER citation. The live view is restored unchanged after export.
- **References.** README cites WIPER (Yue et al. 2019), WINNER (Nguyen et al.
  2022) and DEMA (Weng et al. 2022) inline and in a new Citation section; added
  `CITATION.cff` and `docs/METHODS.md` (pipeline, data contract, known
  limitations). DOIs verified via PubMed.

## 1.147 - 2026-12-20

Scientific-integrity fixes in the SPINNER integration layer. WIPER1, WIPER2
and WINNER are not modified. On valid input every engine output is
bit-identical to 1.145, except where node identifiers were previously mangled
(e.g. `007` and `7` merged); see `docs/SCIENTIFIC_INTEGRITY_REPORT.md`.

- **Removed client-side score fabrication.** `index.html` replaced
  `window.fetch` so any failed `/api/analyze` call (backend down, `400`, `429`
  rate limit, `5xx`) returned `200` with invented WIPER1/WIPER2/WINNER values.
  The explorer now shows the real error.
- **No raw weights under engine labels.** When an edge had no WIPER score
  (engine not computed, zero-weight edge, WIPER1-only novel edge), the UI
  showed its raw weight and raw rank labelled as the WIPER1/WIPER2 value, in
  the canvas, details, search and "shown network" export. Missing scores are
  now shown as missing; if an engine was not computed for the network the view
  switches to the labelled Raw metric with a notice. The trip planner no
  longer gives edges without a value a default probability of 1e-6 (which also
  made zero-weight edges traversable); such edges are not traversable in that
  mode. A failed analysis now clears the previous network, legends and route
  instead of leaving its scores on screen.
- **Input validation instead of coercion.** Non-numeric, missing, NaN/inf and
  out-of-range weights were silently turned into `0` (dropping the edge) or
  clipped; conflicting duplicate pairs silently kept the last weight; a
  first edge with a number-like weight (`0.9x`) was dropped as a "header"
  (detected headers are now always reported in `summary.notices`);
  numeric-looking node IDs were
  rewritten (`007`→`7`, `7157`→`7157.0`). These are now rejected with line
  numbers, or kept verbatim. Self-loops and repeated identical pairs are
  reported in `summary.input` / `summary.warnings`.
- **Weights must be strictly between 0 and 1** (`0 < w < 1`), as interaction
  probabilities (confirmed by Prof. Chen). Weights of exactly 0 or 1 are now
  rejected with line numbers; previously 0 silently removed the edge from all
  engines and 1.0 often made WIPER2 fail. The network generator keeps
  generated weights within 0.001–0.999.
- **Thresholding recommended before analysis.** A weight of 0 means no
  probability of interaction, so the error for zero-weight edges now
  recommends filtering the PPI data with a confidence threshold first (e.g.
  weight ≥ 0.5, lab guidance). The README and integration guide explain how;
  SPINNER itself does not filter edges.
- **Accurate engine-failure messages.** WIPER1/WIPER2 failure messages
  advised users to "break tied edge weights" (i.e. alter their data), and
  memory/overflow errors in any engine were described as tied-path enumeration
  problems. Each failure now states its real cause and that no values are
  substituted. WIPER2 failures on networks with weights within about 1e-12
  of 1, a known engine limitation, are explained, including when they surface
  as the path-cap error.
- **WIPER2 `comparable` flag** for edges with co-path degree 0 and positive
  path load (the barbell ranking anomaly); scores unchanged.
- WIPER2 path-load detail now uses the request's `maxPathsPerPair`; the Vercel
  function forwards `maxPathsPerPair` like the local server.
- `summary.provenance` records engine versions and parameters.
- Validation harness in `validation/` (synthetic panel, before/after
  comparison, reproduction scripts) and `tests/test_scientific_integrity.py`.

## 1.146 - 2026-12-15

Fixed: node names from a shared network can no longer run script in the page.

- An edge's node names in the results table and in the selection details were
  written into the page without escaping, so a network opened from a crafted
  link (`#data=`, `#edges=`, `?edges=`) could run script in SPINNER's page.
  They are escaped now, as node names already were elsewhere.

## 1.145 - 2026-12-01

Developer keys can also live in one variable per partner.

- Besides `SPINNER_API_KEYS`, the key check now reads every variable named
  `SPINNER_API_KEYS_<NAME>` (same `key`, `key:label` or `key:label:YYYY-MM-DD`
  format). A partner such as SDD Targets gets `SPINNER_API_KEYS_SDD_TARGETS`, so
  adding or revoking that partner never means retyping the shared list, which
  Vercel cannot show once it is stored as a sensitive variable.
## 1.144 - 2026-11-27

Rate limiter also reads Vercel KV / Upstash integration env names.

- Vercel's Upstash (KV) integration injects `KV_REST_API_URL` / `KV_REST_API_TOKEN`
  (the same Upstash REST endpoint + token) rather than `UPSTASH_REDIS_REST_*`.
  `_check_rate` now accepts either, so rate limiting turns on automatically when
  the Upstash store is connected through Vercel. Still fails open if neither is set.
## 1.143 - 2026-11-27

Developer API keys can now carry an enforced expiry date.

- A `SPINNER_API_KEYS` entry may be `key`, `key:label`, or
  `key:label:YYYY-MM-DD`. Past the date, the key is rejected with HTTP 401
  (`X-API-Key-Status: expired:<date>`) instead of granting unlimited access;
  the holder can drop the header to use the open rate-limited tier, or get a
  renewed key. A malformed date is ignored (the key keeps working) so a typo
  can never lock everyone out. Keys with no date never expire (e.g. the owner
  master key).
## 1.142 - 2026-11-27

Public hosting: open + free, with rate-limited agentic access.

- **Vercel deploy made real.** Added `requirements.txt` (wiper-net/winner-net,
  pulling numpy/pandas/scipy; no numba) so the `api/analyze.py` function builds,
  and set its memory/duration. Target: `spinner.aimed-lab.org`. See `DEPLOY.md`.
- **Rate limiting on `POST /api/analyze`.** 100 requests/hour per client IP
  (configurable via `SPINNER_RATE_LIMIT`); over the limit returns HTTP 429 with
  `Retry-After`. Responses carry `X-RateLimit-Limit/Remaining/Reset`. Implemented
  as a Redis sliding-window log (Upstash REST); a rejected request is not
  counted, and any store error **fails open**. Disabled (open) until the Upstash
  env vars are set, so it is never a hard dependency.
- **Developer API keys bypass the limit.** `X-API-Key` or `Authorization: Bearer`
  checked against a static allowlist in `SPINNER_API_KEYS` (supports `key:label`),
  for lab members and smartdrugdiscovery.org partners.

## 1.141 — 2026-06-11

Map-first default view + fill the canvas to the bottom.

- **Results table collapsed by default.** The explorer now boots map-first —
  the Edges/Nodes table starts collapsed to its bottom bar (`click to expand`),
  giving the network the full height. Expanding/maximizing still works as
  before.
- **No more bottom dead band.** The layout reserved a 56px topbar height that
  this (topbarless) layout never renders, so the sidebar and canvas stopped
  short of the viewport bottom. The workspace now fills the full height, and
  the collapsed-results reserve was trimmed to match the fixed bar — the canvas
  meets the results bar flush and the left rail extends all the way down.

## 1.140 — 2026-06-11

Fix: ~30s blank canvas on the first analysis after a cold start.

- The WIPER/WINNER engines are numba-JIT-compiled; the first `/api/analyze`
  after a server start paid a one-time ~30-40s compile, during which the
  explorer canvas sat blank.
- The server now **pre-compiles those kernels in a background daemon thread at
  boot** (a tiny throwaway analysis), so the first real page load is fast
  (~2s). The server still accepts connections immediately while warming —
  serving is never blocked — and the warm-up is best-effort (any failure is
  swallowed). Network-only, no behavior change.

## 1.139 — 2026-06-11

Fix: `http://localhost:<port>` served a blank page.

- The server bound IPv4 `127.0.0.1` only, but `localhost` often resolves to
  IPv6 `::1` first (notably on macOS), so a `localhost` tab got
  connection-refused and rendered nothing — only `127.0.0.1` worked.
- The server now binds **both** loopback families (`127.0.0.1` and `::1`) by
  default, so `localhost` works regardless of resolution. It stays
  **loopback-only** (no LAN exposure) and falls back to IPv4 alone if IPv6 is
  unavailable. Non-loopback `--host` values bind once, unchanged.

## 1.138 — 2026-06-11

Left **size dock** — legends and their controllers, off the canvas.

- The node-size and edge-size **legends plus their controllers** now live in a
  collapsible left panel docked beside the canvas (not floating over it), so the
  network gets the full remaining width.
  - **Edge size** card: edge-score controller (Raw / WIPER1 / WIPER2, UFC / W,
    Linear / Log₂) + the edge-width legend.
  - **Node size** card: node-radius controller (Linear / Log₂, Relative /
    Absolute, min, ratio slider) + the node-size legend.
- These controllers were **moved out of the gear popover** (single home). The
  gear keeps Layout, Edges shown, Nodes shown, Declutter, and the Side-panel
  toggle.
- A **‹ / ›** handle collapses the dock to a thin rail; the gear's **Side panel**
  switch hides it entirely for maximum canvas.

## 1.137 — 2026-06-11

Follow-ups to the explorer readability features.

- **Header count badge now reflects the current view.** `N/total nodes,
  M/total edges shown` is recomputed from what is actually drawn after
  filtering **and** off-screen culling, and updates on every pan/zoom (not just
  on filter changes). Zooming in now shows e.g. `15/34 nodes, 22/78 edges`.
- **Legends are user-toggleable.** New **Legends** switch in Network Display
  shows/hides the node-size and edge-width legends on the canvas (default on).
- The node-size control (the **ratio** slider under *Node radius*) lives in the
  Network Display popover (gear icon) — unchanged, just clarified relative to
  the on-canvas legends.

## 1.136 — 2026-06-11

Two explorer readability features (Network Display settings).

### Node size ratio + zoom-steady sizing
- New **ratio** slider (1–100) under *Node radius* sets the largest-to-smallest
  display ratio directly: the smallest node holds the `min` radius and the
  largest is `min × ratio`. (Replaces the old `×fold` field; relative mode.)
- Node glyph sizes now stay **visually steady as you zoom** — radii, edge
  stroke widths, and labels are counter-scaled by `1/zoom`, so zooming changes
  only spacing, not marker/label sizes. At fit (zoom = 1) rendering is
  unchanged. The `min`/`max` px inputs apply in Absolute mode; the ratio slider
  in Relative mode (controls auto-show per mode).

### Off-screen culling (declutter)
- New **Declutter** toggle (on by default): when zoomed in, any node whose
  **center** falls outside the viewport is hidden, along with every edge that
  touches it — cutting edge clutter. At fit / zoomed-out the viewport covers the
  whole graph, so nothing is culled. Recomputed on every pan/zoom.

## 1.135 — 2026-06-09

Assistant copilot: offline fallback so queries still work when the shared
agent service is down.

- A free-form **network-analysis** request ("analyze the network", "rank the
  top hubs", "top 5 important nodes") used to just error if the agent service
  (`:8088`) was unreachable. It now falls back to SPINNER's **own** WIPER /
  WINNER engines: it summarizes the on-screen results, or re-runs
  `POST /api/analyze` on the current edge list, and returns the top nodes by
  WINNER leverage plus the top WIPER2 edges. A `↺ agent service offline` note
  marks the local run, and `top N` is honored.
- **Stays network-only** — the fallback uses no expression data, no API key,
  and no LLM. Drug-target ranking (importance × cross-cell selectivity) still
  requires the agent service + GeneTerrain; the reply says so.
- Non-analysis requests still show the "start `run.sh`" notice.

## 1.134 — 2026-06-08

Assistant copilot: fix the panel flickering on open and on each reply.

- **No more message churn.** A reply (or an error) used to be drawn by adding a
  `…` placeholder bubble and then *removing* it to add the real message — a
  visible add/remove flash, especially fast when the agent service is
  unreachable. The placeholder is now a single persistent bubble that is
  rewritten **in place** into the first text, tool note, or error, so the
  message count never dips. The indicator animates via a new
  `.chatMessage.thinking` style.
- **Smoother drawer slide-in.** The Assistant drawer is promoted to its own
  compositor layer (`will-change: transform`), removing the repaint flicker
  during the open animation.
- Unrelated to the UI, the failed-query message already points at the cause:
  the shared agent service (`run.sh`, default `:8088`) must be running for
  free-form requests — terse UI commands still work offline.

## 1.133 — 2026-06-07

Fix: collapsing the results table left no way to restore it (the collapsed row
shrank to ~2px and the header was clipped/off-screen). The collapsed state is
now a fixed bar pinned to the viewport bottom — always visible, labeled
`N / N edges · click to expand`, and restored by clicking anywhere on it (or
the chevron). The workbench reserves bottom padding so the canvas isn't hidden
behind the bar.

## 1.132 — 2026-06-07

Results table redesign for usability.

- The Edges/Nodes table now scrolls **internally** within a fixed-height
  region (default ~7 rows, sticky headers) instead of growing the page — which
  had made it look like a 2-row table.
- New header controls: a row-count chip (`78 / 78 edges`, `(filtered)` when a
  filter is active), a **maximize / restore** toggle (table fills the
  workspace, canvas shrinks to a strip), and a **collapse / expand** toggle
  (header only). The drag-resize handle still works.

## 1.131 — 2026-06-07

Copilot fix: the Assistant now operates on the **currently-loaded network**.

- The Assistant sends the UI's current edge list to the agent service, so
  "analyze the network / this network / the current network" runs
  `spinner_analyze` on what's on screen (previously the stateless service had
  no knowledge of the loaded graph and replied "no network analyzed yet").
- The local-vs-copilot router no longer treats `analyze` / `geneterrain` /
  `rescore` as local UI commands — those reach the copilot; pure UI toggles
  and routing stay local.

## 1.130 — 2026-06-07

Assistant copilot. The Assistant drawer can now drive the full
SPINNER → GeneTerrain drug-target workflow via a shared LLM agent service.

### Assistant copilot (`app.js`, `index.html`, `styles.css`)
- Free-form requests ("analyze this network and rank monocyte drug targets,
  then give me a GeneTerrain link") stream to a shared agent service
  (Grok-backed; default `http://127.0.0.1:8088`, override via `?agent=` or
  `localStorage.agentBase`). Tool activity renders as compact notes; a
  GeneTerrain target-map link renders as a clickable result.
- Direct, terse UI commands (WIPER1/2, top N, layout, plan trip, generate,
  geneterrain, analyze) still run **locally and instantly** — the router only
  sends sentence-like requests to the copilot.
- Graceful in-panel notice if the service is unreachable.
- **SPINNER stays network-only**: the LLM and the API key live entirely in the
  shared agent service, never in SPINNER. See the
  [spinner-agent-console](https://github.com/aimed-lab/spinner-agent-console)
  repo for that service.

## 1.120 — 2026-06-07

GeneTerrain interoperability. SPINNER remains network-only; this release adds
a one-click bridge to the standalone GeneTerrain (GTKM) drug-target map.

### Open in GeneTerrain (`app.js`, `index.html`)
- New **Export → "Open in GeneTerrain"** button: serializes the current WINNER
  node scores (the network-leverage / potency layer) as a `gene\tscore` TSV,
  base64-encodes it, and opens GeneTerrain's Targets view with the data in the
  URL fragment — `…/?view=targets#net=<base64 TSV>` — so no hosting is needed.
- GeneTerrain fuses that leverage layer with a SIGnature gene-importance matrix
  to rank drug targets by potency × importance × cross-cell selectivity.
- The GeneTerrain base URL is asked once and remembered in `localStorage`.
- The same `#net=` / `?net=` contract is agent-operable directly from
  `/api/analyze` output — one workflow, two front doors (human button / agent URL).
- No expression or attribution data enters SPINNER's scoring. Documented in
  `docs/INTEGRATION.md` §3.

## 1.110 — 2026-06-03

Deep-link data loading and dense-graph robustness. Builds on the 1.100
redesign; the `POST /api/analyze` contract is unchanged (additive summary
fields only).

### Deep-link loader (`app.js`)
- Launch SPINNER with an external dataset at boot, in precedence order:
  - embedded hash payload — `#data=<base64 JSON>`, `#edges=<base64 TSV>`,
    or `#text=<URI-encoded TSV>` (self-contained link, no hosting needed);
  - `?edges=<url>` — fetches a tab-separated edge list cross-origin (good
    for large datasets);
  - `postMessage({type:'spinner:load', ...})` from a parent frame, with a
    `spinner:loaded` acknowledgement.
- Query options honored alongside all paths: `?title=`, `?iterations=`,
  `?novel=1`. A failed fetch falls back to the demo network with a chat
  notice.

### Dense-graph robustness (`webapp.py`)
- WIPER1, WIPER2, and WINNER are scored independently and each guarded
  against `(RuntimeError, MemoryError, OverflowError)`, so raw edges plus
  whichever engines succeed always return instead of failing the whole
  request. The response carries `summary.warnings` and per-engine
  `wiper1Available` / `wiper2Available` / `winnerAvailable` flags, plus an
  optional `maxPathsPerPair` request parameter.
- Recursion limit and request-thread C-stack raised so deep-but-bounded
  WIPER path enumeration completes on mid-size graphs.

### Edge rendering (`app.js`)
- Edges fall back to raw weight for width, filtering, and ranking when the
  selected WIPER metric is unavailable, so a degraded graph still renders
  its edges instead of showing none.

## 1.100 — 2026-05-08

Full GUI redesign of the SPINNER explorer, delivered as a Claude Design
handoff bundle. The Python backend (`POST /api/analyze`) and served
filenames are unchanged; the JavaScript contract is preserved.

### New explorer chrome
- Map-first canvas in the spirit of Google Maps: floating search box top-left,
  gear + fullscreen stack top-right, `+ / −` zoom stack bottom-right.
- Gridded SVG canvas (20 px fine, 100 px major) that pans and zooms with the
  graph; light- and dark-mode aware.
- Status badge in the header reports `nodes shown / total · edges shown / total`.
- Polished scientific palette — IBM Plex Sans/Mono, warm-paper surfaces,
  tabular numerals, fine 1 px borders, dark mode preserved.

### Sidebar workflow
- Collapsible left nav with icon glyphs for **Build**, **Results**, **Export**,
  **Tidy**, **Assistant**. Sidebar starts collapsed; the SPINNER icon doubles
  as the home / expand control.
- **Build** panel merges the former Input and Generate steps. Synthetic graph
  controls (Random / Scale-free, node count, edge count, w<sub>min</sub> / w<sub>max</sub>) sit
  above file upload, paste-edge-list, project name, iterations, device, and
  the WIPER1 novel-edge toggle.
- **Tidy** wipes node positions, re-seeds, and re-runs the force-directed
  simulation, then resets zoom to fit.

### Network generation & layout
- One-click synthetic network generation (Random or scale-free); page boots
  with a default scale-free graph (34 nodes, 78 edges, w ∈ [0.10, 0.95]).
- Force-directed layout reworked for short, balanced edges:
  - Springs target a short rest length scaled by edge weight; spring stiffness
    scales with weight so strong ties cinch tight.
  - Repulsion is a soft, short-range 1/r² push scaled by node radii.
  - Hard collision boost prevents overlap.
  - The **Iterations** input now caps the simulation; no ticks are skipped.
- DEMA, Force, and Organic layout modes are all selectable from the settings
  popover.
- `overflow: visible` on the SVG so edges connected to off-canvas nodes no
  longer vanish during pan / zoom.

### Search
- Map-style search box with shadowed pill input; results dropdown only renders
  while the field is focused.
- Matched nodes and edges glow with the accent color and pulse softly; the
  rest of the network dims to ~15 % so matches stand out.

### Directions / route planning
- Google Maps-style directions card slides down from beneath the search bar.
  Travel-mode tab strip across the top — **Hops · Raw · W1 · W2** — with a
  blue underline on the active mode and a borderless circular close X.
- From / to inputs flank a vertical rail (origin dot → dotted line →
  destination square) with a circular swap button that rotates 180 ° on hover.
- Routes auto-compute as inputs change. Path costs use −log p summation over
  edge probabilities (raw weight, WIPER1 weight, WIPER2 weight) so shortest
  paths reflect real probabilistic cost.
- Selected route highlights in red (#e23b2b, dashed) with the selected leg in
  deeper red; non-route edges, nodes, and labels all dim out.
- `centerRoute` reserves a left-side gutter for the directions card and fits
  the entire highlighted path inside the remaining viewport, without
  obstructing the route.
- Per-leg detail rows show `p`, `−log p`, the running `Σ −log p` and `Π p`.

### Network display settings
- Settings popover with dedicated controls for:
  - **Layout** — DEMA / Force / Organic.
  - **Edge score** — Raw / WIPER1 / WIPER2, with **UFC / W** sub-toggle and
    Linear / Log₂ scaling. Default edge score is **W**.
  - **Edges shown** — All / Top N / Top % / ≥ score. The number row collapses
    to just the input relevant to the active filter mode.
  - **Nodes shown** — same All / Top N / Top % / ≥ score pattern.
  - **Node radius** — Linear / Log₂ × Relative / Absolute, plus min, max, and
    relative-fold inputs.
- Selection details follow the active metric: edge cards show only the
  selected score, rank, initial value, and reason; node cards show their
  incident edges using the active metric.
- Edge widths now span roughly an 11 × ratio (≈ 0.8 px → 8.8 px) with a
  `t^1.5` curve so weak ties stay as hairlines and strong ties read clearly.
- Selection details and the "Show selection details" pill stay hidden until
  the user clicks a node, edge, or search result.

### Assistant
- Right-side slide-over drawer with a scrim, opened from the **Assistant**
  nav item. Esc, scrim click, and the × button all close it.
- Composer with `⌘ ⏎ to send` hint; the assistant copilot can be wired to
  network generation, ranking, and route planning prompts.

### Results & export
- Results table with **Edges** / **Nodes** tabs, sticky headers, monospace
  numerals, row filter input, and a left indigo bar on the selected row.
- Export panel covers Geneterrain, SVG visualization, shown-network TSV,
  edge / node tables, Notion (.md), Word (.doc), and Excel (.xls).

### Reliability
- Client-side fallback for `POST /api/analyze` synthesizes plausible
  WIPER1 / WIPER2 / path-load values when the Python backend is unreachable
  (e.g. opening `index.html` directly), so the explorer always renders a
  network in static previews.

## 0.1.0 — initial release

- Core SPINNER pipeline: WIPER1, WIPER2, WINNER scoring with path-flow
  pathload, served by a small local `http.server` web app at
  `POST /api/analyze`.
- Plain HTML/CSS/JS frontend with a network explorer, ranking tables, and
  TSV / SVG export.
