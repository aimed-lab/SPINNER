# Integrating SPINNER into another application

This guide is for developers of a **third-party tool** who want to pass a
network into SPINNER as part of a larger workflow — either to let users explore
it visually, or to score it programmatically.

There are two integration surfaces:

1. **Deep-link the explorer** — open the SPINNER UI with data attached; it
   loads and analyzes on boot. Best for "Open in SPINNER" buttons and embedded
   iframes.
2. **Call the scoring API** — `POST /api/analyze` returns WIPER1 / WIPER2 /
   WINNER results as JSON, no UI. Best for headless pipelines.

Both treat the edge list as the unit of data. SPINNER never persists it; each
deep-link or API call is stateless.

---

## Edge-list format

A tab-, comma-, or whitespace-delimited list. Columns: `node1`, `node2`,
`weight`, where weight is the interaction probability, **strictly between 0
and 1** (`0 < weight < 1`; exactly 0 or 1 is not a valid probability of
interaction and is rejected). A header row is
optional: the first line is a header only if its weight field is not a number,
not a missing-value marker (`NA`, `null`, …) and does not start like a number
(`0.9x`, `0,9`); a detected header is always reported in `summary.notices`.
Lines starting with `#` and a leading UTF-8 BOM are
ignored. Node identifiers are kept verbatim (`007` stays `007`); extra columns
are ignored.

Input is validated, never coerced. The request is rejected with `400` and the
offending line numbers if any line has fewer than three fields, a weight that
is not a finite number, a weight that is not strictly between 0 and 1, or if
the same pair is listed twice with different weights. Self-loops and repeated
identical pairs are accepted and reported in `summary.input` and
`summary.warnings`.

### Prepare the network: apply a confidence threshold first

A weight of 0 means no probability of interaction, and in real data almost
nothing is exactly 0. Filter your PPI data with a confidence threshold
**before** sending it to SPINNER, for example keeping only edges with
weight ≥ 0.5 (lab guidance from Prof. Chen). Choose the threshold for your
study and report it with your results. SPINNER does not filter or threshold
edges itself; if zero-weight edges are submitted, the request is rejected with
their line numbers and this recommendation.

```python
import pandas as pd

edges = pd.read_csv("ppi.tsv", sep="\t")            # node1, node2, weight
edges = edges[edges["weight"] >= 0.5]               # confidence threshold
edges.to_csv("ppi_thresholded.tsv", sep="\t", index=False)
```

```bash
# Same filter with awk, keeping a header line if present
awk -F'\t' 'NR==1 && $3 !~ /^[0-9.]/ {print; next} $3 >= 0.5' ppi.tsv > ppi_thresholded.tsv
```

Weights of exactly 1 are also rejected (probabilities must be below 1); if
your source caps confidence at 1, use the source's own scale (e.g. STRING's
combined score / 1000 gives at most 0.999).

```tsv
node1	node2	weight
A	B	0.92
B	C	0.88
A	C	0.41
```

---

## 1. Deep-link the explorer

Open SPINNER's URL with the data attached. On boot SPINNER picks the data
source in this precedence order:

1. **Embedded hash payload** (`#data=`, `#edges=`, or `#text=`) — the link is
   self-contained; nothing is fetched.
2. **`?edges=<url>`** — SPINNER fetches the URL and reads it as an edge list.
3. **Demo network** — if neither is present (or a fetch fails), SPINNER boots
   the random scale-free demo and, on fetch failure, posts a chat notice.

After loading, SPINNER populates the Build panel and immediately runs
`analyze()`, so the network renders without further interaction.

### 1a. `?edges=<url>` — fetch a hosted edge list

Use when the data already lives somewhere SPINNER can reach over HTTP. The host
must send permissive CORS headers (`Access-Control-Allow-Origin`) because the
fetch is cross-origin from SPINNER's page.

```
http://127.0.0.1:8765/?edges=https://example.org/networks/study42.tsv&title=Study%2042
```

Pros: short URLs, data stays server-side, good for large graphs.
Cons: needs a reachable, CORS-enabled endpoint.

### 1b. `#edges=` / `#text=` / `#data=` — embed the data in the link

The data rides in the URL fragment (`#…`), which is never sent to the server —
it stays client-side. Use when you don't want to host a file.

| Param | Encoding | Carries |
| --- | --- | --- |
| `#text=` | URI-encoded TSV (`encodeURIComponent`) | edge list only |
| `#edges=` | base64 of the TSV | edge list only |
| `#data=` | base64 of a JSON object | edge list **+ parameters** |

The `#data=` JSON object fields:

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `text` | string | — | **Required.** The edge list. |
| `iterations` | number | 80 | WIPER/WINNER iteration cap. |
| `includeNovel` | boolean | false | Include WIPER1 novel candidate edges. |
| `device` | string | `"cpu"` | `cpu` / `auto` / `cuda` / `mps`. |
| `projectName` | string | — | Prefills the project-name field. |
| `projectFolder` | string | — | Prefills the folder/study field. |

Base64 must be UTF-8 safe. In the browser:

```js
function spinnerHashLink(base, tsv, opts = {}) {
  const b64 = btoa(unescape(encodeURIComponent(tsv)));     // UTF-8 → base64
  const qs = new URLSearchParams(opts).toString();          // title/iterations/novel
  return `${base}/#edges=${b64}${qs ? "&" + qs : ""}`;
}

// With parameters embedded instead of query string:
function spinnerDataLink(base, payload) {
  const json = JSON.stringify(payload);                     // {text, iterations, ...}
  const b64 = btoa(unescape(encodeURIComponent(json)));
  return `${base}/#data=${b64}`;
}

window.open(spinnerHashLink("http://127.0.0.1:8765", "A\tB\t0.92\nB\tC\t0.88",
  { title: "My study", iterations: "80" }), "_blank");
```

In Python (e.g. to render a link from a server-side tool):

```python
import base64, json, urllib.parse

def spinner_data_link(base: str, text: str, **params) -> str:
    payload = {"text": text, **params}
    b64 = base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
    return f"{base}/#data={b64}"

print(spinner_data_link("http://127.0.0.1:8765",
                        "A\tB\t0.92\nB\tC\t0.88", iterations=80, includeNovel=False))
```

### 1c. Query options (work with any transport)

| Query param | Effect |
| --- | --- |
| `?title=<label>` | Sets the browser tab title to `<label> · SPINNER`. |
| `?iterations=<n>` | Iteration cap (overridden by `#data`'s own value if both set). |
| `?novel=1` | Enable WIPER1 novel candidate edges. |

### 1d. Embed in an iframe and push data with `postMessage`

For a tighter embed, host SPINNER in an iframe and send data after it loads.
SPINNER listens for a `spinner:load` message and replies with `spinner:loaded`.

```html
<iframe id="spinner" src="http://127.0.0.1:8765" style="width:100%;height:80vh;border:0"></iframe>
<script>
  const frame = document.getElementById("spinner");
  frame.addEventListener("load", () => {
    frame.contentWindow.postMessage({
      type: "spinner:load",
      text: "A\tB\t0.92\nB\tC\t0.88",
      iterations: 80,
      includeNovel: false,
      // projectName, projectFolder, device also accepted
    }, "*");
  });
  window.addEventListener("message", (e) => {
    if (e.data && e.data.type === "spinner:loaded") {
      console.log("SPINNER loaded the network:", e.data.ok);  // false if payload was empty/invalid
    }
  });
</script>
```

The message payload accepts the same fields as the `#data=` JSON object.
`spinner:loaded`'s `ok` is `false` when the payload had no usable `text`.

---

## 2. Call the scoring API (`POST /api/analyze`)

Run the engines without the UI. Useful for batch scoring, pipelines, or
precomputing results before a deep-link.

### Request

`POST /api/analyze` with a JSON body:

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `text` | string | — | **Required.** Edge list (TSV/CSV/whitespace). |
| `iterations` | number | 80 | WIPER/WINNER iteration cap. |
| `includeNovel` | boolean | false | Include WIPER1 novel candidate edges. |
| `device` | string | `"cpu"` | `cpu` / `auto` / `cuda` / `mps`. |
| `maxPathsPerPair` | number | 1024 | Cap on tied shortest paths enumerated per node pair (bounds WIPER2 cost on dense graphs). |

All responses include `Access-Control-Allow-Origin: *` and the server answers
`OPTIONS` preflight, so browser clients can call it cross-origin.

```bash
curl -s http://127.0.0.1:8765/api/analyze \
  -H 'Content-Type: application/json' \
  -d '{"text":"A\tB\t0.92\nB\tC\t0.88\nA\tC\t0.41","iterations":80}'
```

```python
import requests
r = requests.post("http://127.0.0.1:8765/api/analyze",
                  json={"text": "A\tB\t0.92\nB\tC\t0.88", "iterations": 80})
r.raise_for_status()
result = r.json()
print(result["summary"])
```

### Response (`200`)

```jsonc
{
  "nodes": [
    {
      "id": "A",
      "degree": 2,
      "weightedDegree": 1.33,
      "winner0": 1.0,          // initial WINNER score
      "winnerInitialWeight": 1.33,
      "winner": 1.07,          // final WINNER score (used for node size)
      "winnerWeight": 1.42,
      "logWinner": 0.097,
      "rank": 1
    }
  ],
  "edges": [
    {
      "id": "A\tB",
      "source": "A",
      "target": "B",
      "rawWeight": 0.92,
      "rawRank": 1,
      "isInput": true,
      "extended": false,        // true = WIPER1 novel candidate edge
      "wiper1": { "score": 1.77, "weight": 0.93, "ufc0": 1.6, "w0": 0.9, "rank": 4, /* … */ },
      "wiper2": { "score": 7.9,  "weight": 0.81, "pathLoad": 32.3, "coPathDegree": 28, "rank": 1, /* … */ }
    }
  ],
  "summary": {
    "nodeCount": 3,
    "inputEdgeCount": 3,
    "edgeCount": 3,
    "iterations": 80,
    "includeNovel": false,
    "wiper1Available": true,
    "wiper2Available": true,
    "winnerAvailable": true
  }
}
```

Notes:

- An edge's `wiper1` / `wiper2` object is `null` if that engine was skipped
  (see graceful degradation below). `rawWeight` / `rawRank` are always present.
- `score` is the final UFC; `weight` is the final probabilistic W. `ufc0` /
  `w0` are the initial values; `rank` is the competition rank.
- `wiper2` adds path-flow fields: `pathLoad`, `coPathDegree`, `pairCount`,
  `copathIsolated` and `comparable`. `comparable: false` (with a `note`) marks
  an edge that carries shortest-path flow but shares no shortest path with any
  other edge: WIPER2 keeps its path load as its score while other edges start
  from the WINNER `wdeg²/deg` score, so its WIPER2 rank is not directly
  comparable. Scores are always reported exactly as the engine returns them.
- `summary.input` describes what was read: `header`, and `{count, items}`
  listings (at most 50 items each) of `selfLoopsExcluded`,
  `repeatedIdenticalPairs` and `nearUnitWeightEdges` (weights below 1 but so
  close to it that a there-and-back step costs less than WIPER2's tie
  tolerance, e.g. 0.99999999999999).
- `summary.notices` (array of strings) reports how the input was read, e.g.
  that line 1 was taken as a column header. Notices are informational;
  `summary.warnings` are caveats about the results.
- `summary.provenance` records the engine versions and every parameter used
  (σ, iterations, tie tolerance, path cap, …) so results can be reproduced.

### Graceful degradation on dense graphs

Dense or heavily tied-weight graphs can overwhelm WIPER's shortest-path
enumeration (more than `maxPathsPerPair` tied paths for a pair, memory, or the
recursion limit). WIPER2 also often fails on networks that contain an edge
whose weight is within about 1e-12 of 1 (a known engine limitation; whether
it fails depends on the network and node order). Exactly 1.0 is rejected as
input. Rather than failing the whole
request, SPINNER scores WIPER1, WIPER2, and WINNER **independently** and guards
each. When an engine is not computed, **no approximate values are substituted**:

- the request still returns `200` with raw edges plus whatever scored;
- the skipped engine's per-edge object is `null`;
- `summary.wiper1Available` / `wiper2Available` / `winnerAvailable` flag what
  ran;
- `summary.warnings` (array of strings) states the actual cause.

```jsonc
{
  "summary": {
    "wiper1Available": false,
    "wiper2Available": false,
    "winnerAvailable": true,
    "warnings": [
      "WIPER1 not computed — ran out of memory. No approximate values are substituted.",
      "WIPER2 not computed — at least one node pair has more than max_paths_per_pair=1024 tied shortest paths. No approximate values are substituted."
    ]
  }
}
```

If WIPER2 hits the tied-path cap on a network without near-1.0 weights, a
higher `maxPathsPerPair` lets it enumerate more paths (at more cost); with
near-1.0 weights the warning says that raising the cap will not help. (The
explorer UI always uses the default cap of 1024.) Do not alter edge
weights to break ties: that changes the network being analysed. When consuming
results, treat `wiper1` / `wiper2` as optional; an absent score means "not
computed", never zero. The explorer follows the same rule: a missing engine
score is shown as missing (never replaced by the raw weight), and if an engine
was not computed for the whole network the view switches to the labelled Raw
metric with a notice, and the trip planner never routes through an edge that
has no positive value in the selected mode (no default probability).

### Errors (`400`)

Invalid input (empty edge list, unparseable body, or any validation failure
listed under *Edge-list format*) returns `400` with `{ "error": "<message>" }`
naming the offending lines. The explorer shows that error; it never renders
locally invented scores (a former client-side fallback that did so on any
non-`200` response has been removed). A skipped engine on a valid graph is **not** an
error — that path returns `200` with warnings as above.

---

## 3. Hand off to GeneTerrain (drug-target map)

SPINNER stays **network-only**; gene-expression / attribution scoring lives in
the separate **GeneTerrain** app (GTKM). The **Export → "Open in GeneTerrain"**
button bridges them: it serializes the current **WINNER node scores** (the
network-leverage / potency layer) and opens GeneTerrain's Targets view with the
data embedded in the URL fragment — no hosting required:

```
<geneterrain-base>/?view=targets#net=<base64 of "gene\tscore" TSV>
```

GeneTerrain then fuses that leverage layer with a **SIGnature** gene-importance
matrix (loaded there) to rank drug targets by potency × importance × cross-cell
selectivity. The GeneTerrain base URL is asked once and remembered in
`localStorage` (`geneterrainBase`). The same `#net=` / `?net=` contract is
agent-operable — a tool can assemble the URL directly from `/api/analyze`
output. This keeps expression data out of SPINNER while making the two tools
compose for either a human (button) or an agent (URL).

---

## Endpoint summary

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` , `/index.html`, `/app.js`, `/styles.css` | Serve the explorer UI. |
| `GET` | `/whatsnew.json` | Version + recent release notes (generated from `CHANGELOG.md` by `scripts/gen_whatsnew.py`; powers the in-app version pill and "What's new" dialog). |
| `POST` | `/api/analyze` | Score an edge list; returns JSON. |
| `OPTIONS` | `/api/analyze` | CORS preflight. |

Default bind is `127.0.0.1:8765` (`spinner-web --host … --port …`). Replace the
host/port in the examples with wherever you run it.
