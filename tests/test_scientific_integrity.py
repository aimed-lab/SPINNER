"""Regression tests for the scientific-integrity fixes (see
docs/SCIENTIFIC_INTEGRITY_REPORT.md). Each test pins one reproduced defect.

The engine-fidelity tests assert *exact* equality with direct WIPER1 / WIPER2 /
WINNER calls: SPINNER must pass engine results through unmodified.
"""

from __future__ import annotations

import importlib.util
import io
import itertools
import json
import math
import random
import re
import shutil
import subprocess
import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from spinner import webapp
from spinner.webapp import (
    InputValidationError,
    analyze_edges_text,
    parse_edge_list,
    read_interactions_text,
)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "validation"))
from synthetic_panel import NEAR_ONE, barbell, barabasi_albert, square_near_one  # noqa: E402


def _edge(payload, a, b):
    key = webapp._key(a, b)
    return next(e for e in payload["edges"] if e["id"] == key)


# ---------------------------------------------------------------------------
# P0-1: the browser must never fabricate scores.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["index.html", "app.js"])
def test_frontend_has_no_client_side_score_synthesis(name):
    source = (ROOT / "src" / "spinner" / "web" / name).read_text(encoding="utf-8")
    # No reassignment of fetch in any spelling (window.fetch=, globalThis.fetch =, ...).
    assert not re.search(r"\bfetch\s*=(?!=)", source)
    assert "localAnalyze" not in source


WEB_JS = ROOT / "src" / "spinner" / "web" / "app.js"


def _js_function(source: str, name: str) -> str:
    start = source.index(f"function {name}(")
    depth, i = 0, source.index("{", start)
    while True:
        depth += {"{": 1, "}": -1}.get(source[i], 0)
        i += 1
        if depth == 0:
            return source[start:i]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_frontend_never_shows_raw_weight_under_an_engine_label():
    # With WIPER2 missing for an edge, the WIPER2 value and rank must be null,
    # not the raw weight / raw rank (the old edgeValue/edgeRank fallback).
    src = WEB_JS.read_text(encoding="utf-8")
    script = "\n".join(_js_function(src, n) for n in ("edgeScoreObject", "edgeValue", "edgeRank")) + """
const state = { metric: "wiper2", edgeMeasure: "weight" };
const missing = { rawWeight: 0.7, rawRank: 3, wiper1: { weight: 0.5, score: 1.2, rank: 2 }, wiper2: null };
const present = { rawWeight: 0.7, rawRank: 3, wiper1: null, wiper2: { weight: 0.4, score: 2.5, rank: 1 } };
console.log(JSON.stringify([
  edgeValue(missing), edgeRank(missing, "wiper2"), edgeValue(present), edgeRank(present, "wiper2"),
  edgeValue(missing, "raw"), edgeRank(missing, "raw"), edgeValue(present, "wiper1"), edgeRank(present, "wiper1"),
]));
"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == [None, None, 0.4, 1, 0.7, 3, None, None]


ROUTE_FUNCTIONS = ("routeTopWeight", "routeStrength", "routeEdgeCost", "routeModeLabel", "bestRoute")


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_route_planner_never_substitutes_a_probability():
    src = WEB_JS.read_text(encoding="utf-8")
    script = "\n".join(_js_function(src, n) for n in ROUTE_FUNCTIONS) + """
const e = (s, t, raw, w2) => ({ id: s + t, source: s, target: t, rawWeight: raw, wiper1: null, wiper2: w2 === null ? null : { weight: w2 } });
const state = { routeMode: "wiper2", data: {
  nodes: ["A", "B", "C", "D"].map((id) => ({ id })),
  edges: [e("A", "B", 0.9, 0.5), e("B", "C", 0.8, null), e("C", "D", 0, null), e("A", "C", 0.1, 0.2)] } };
const r2 = bestRoute("A", "C", "wiper2");
console.log(JSON.stringify({
  missing: routeStrength(state.data.edges[1], "wiper2"),
  zeroRaw: routeStrength(state.data.edges[2], "raw"),
  missingCost: routeEdgeCost(state.data.edges[1], "wiper2"),
  w2Route: r2 && r2.nodes,
  w2ToD: bestRoute("A", "D", "wiper2"),
  rawToD: bestRoute("A", "D", "raw"),
  rawRoute: bestRoute("A", "C", "raw").nodes,
}));
"""
    out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
    assert out["missing"] is None and out["zeroRaw"] is None and out["missingCost"] is None
    assert out["w2Route"] == ["A", "C"]  # B-C has no WIPER2 value, so A-B-C is not available
    assert out["w2ToD"] is None and out["rawToD"] is None  # C-D: no WIPER2 score, raw weight 0
    assert out["rawRoute"] == ["A", "B", "C"]


def _routes(networks: list[dict], modes: tuple[str, ...]) -> list[dict]:
    """The page's own route for every pair of nodes: [network][mode]["A B"] -> nodes."""
    src = WEB_JS.read_text(encoding="utf-8")
    script = "\n".join(_js_function(src, n) for n in ROUTE_FUNCTIONS) + """
const { networks, modes } = JSON.parse(require("fs").readFileSync(0, "utf8"));
const state = { routeMode: "wiper2", data: null };
console.log(JSON.stringify(networks.map((data) => {
  state.data = data;
  const ids = data.nodes.map((n) => n.id);
  return Object.fromEntries(modes.map((mode) => [mode, Object.fromEntries(ids.flatMap((a) => ids.filter((b) => b > a).map((b) => {
    const route = bestRoute(a, b, mode);
    return [`${a} ${b}`, route && route.nodes];
  })))]));
})));
"""
    done = subprocess.run(["node", "-e", script], input=json.dumps({"networks": networks, "modes": modes}), capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def _net(*edges: tuple[str, str, float]) -> dict:
    return {
        "nodes": [{"id": n} for n in sorted({n for a, b, _ in edges for n in (a, b)})],
        "edges": [{"id": f"{a} {b}", "source": a, "target": b, "rawWeight": 0.5, "wiper1": None, "wiper2": {"weight": w}} for a, b, w in edges],
    }


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_route_by_wiper_weights_follows_the_strong_edges():
    # A WIPER weight is mostly above 1. Capped there, A-C and A-B-C looked alike and the route was the one with the fewest steps.
    weights = [("A", "B", 40.0), ("B", "C", 50.0), ("A", "C", 2.0)]
    # Equal edges: nothing to gain from a detour round the ring.
    ring = [(f"N{i}", f"N{(i + 1) % 6}", 7.0) for i in range(6)]
    strong, scaled, equal = _routes([_net(*weights), _net(*((a, b, w / 100) for a, b, w in weights)), _net(*ring)], ("wiper2", "hops"))
    assert strong["wiper2"]["A C"] == ["A", "B", "C"] and strong["hops"]["A C"] == ["A", "C"]
    assert scaled == strong  # only the weights' proportions count
    assert equal["wiper2"]["N0 N1"] == ["N0", "N1"] and len(equal["wiper2"]["N0 N2"]) == 3


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_route_is_the_strongest_of_all_on_real_scores():
    rng = random.Random(7)
    names = [f"G{i}" for i in range(9)]
    pairs = [(names[i], names[rng.randrange(i)]) for i in range(1, 9)]
    pairs += [p for p in itertools.combinations(names, 2) if p not in pairs and p[::-1] not in pairs and rng.random() < 0.25]
    data = analyze_edges_text("\n".join(f"{a} {b} {rng.uniform(0.2, 0.99):.3f}" for a, b in pairs))
    weight = {
        "raw": lambda e: e["rawWeight"],
        "wiper1": lambda e: e["wiper1"] and e["wiper1"]["weight"],
        "wiper2": lambda e: e["wiper2"] and e["wiper2"]["weight"],
    }
    found = _routes([data], tuple(weight))[0]
    longer = 0
    for mode, value in weight.items():
        links: dict[str, dict[str, float]] = {n: {} for n in names}
        for e in data["edges"]:
            if value(e):
                links[e["source"]][e["target"]] = links[e["target"]][e["source"]] = value(e)
        top = 1.0 if mode == "raw" else max(w for near in links.values() for w in near.values())

        def strengths(at, goal, seen):
            if at == goal:
                yield 1.0, 0
            for other, w in links[at].items():
                if other not in seen:
                    yield from ((w / top * s, n + 1) for s, n in strengths(other, goal, seen | {other}))

        for a, b in itertools.combinations(names, 2):
            route, every = found[mode][f"{a} {b}"], list(strengths(a, b, {a}))
            assert bool(route) == bool(every), (mode, a, b)
            if route:
                mine = math.prod(links[x][y] / top for x, y in zip(route, route[1:]))
                assert mine == pytest.approx(max(s for s, _ in every), rel=1e-6), (mode, a, b)
                longer += mode != "raw" and len(route) - 1 > min(n for _, n in every)
    assert longer > 5  # the scores decide, not the number of steps


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_small_strength_is_never_shown_as_zero():
    src = WEB_JS.read_text(encoding="utf-8")
    script = _js_function(src, "fmt") + _js_function(src, "fmtShare") + "console.log(JSON.stringify([2.34e-7, 0.0004, 0.25, 1, 0, null].map(fmtShare)))"
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(done.stdout) == ["2.3e-7", "4.0e-4", "0.250", "1.000", "0.000", "-"]


def test_failed_analysis_clears_previous_results():
    src = WEB_JS.read_text(encoding="utf-8")
    analyze = _js_function(src, "analyze")
    assert analyze.count("clearResults();") == 2  # network error and non-OK response
    assert "ensureMetricAvailable(result.summary)" in analyze
    assert "ensureRouteModeAvailable(result.summary)" in analyze
    clear = _js_function(src, "clearResults")
    for part in ("els.edgeLegend", "els.sizeLegend", "renderRouteDirections(null)", "explorerSearchResults"):
        assert part in clear


# ---------------------------------------------------------------------------
# P0-2: input is validated, not coerced or silently pruned.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, fragment",
    [
        ("A\tB\t0.9\nB\tC\tabc\n", "line 2"),  # was coerced to 0 -> edge vanished
        ("A\tB\t0.9\nB\tC\n", "fewer than three fields"),  # missing weight -> 0
        ("A\tB\t0.9\nB\tC\tnan\n", "not a number"),
        ("A\tB\t0.9\nB\tC\tinf\n", "not a number"),
        ("A\tB\t0.9\nB\tC\t1.7\n", "0 < w < 1"),  # was clipped to 1.0
        ("A\tB\t0.9\nB\tC\t-0.4\n", "0 < w < 1"),  # was clipped to 0.0
        # Interaction probabilities are strictly between 0 and 1 (Prof. Chen).
        ("A\tB\t0.9\nB\tC\t0\n", "no probability of interaction"),  # was silently unscored
        ("A\tB\t0.9\nB\tC\t0.0\n", "line 2: weight 0.0"),
        ("A\tB\t0.9\nB\tC\t1\n", "out of range on line 2: weight 1"),
        ("A\tB\t1.0\nB\tC\t0.8\n", "out of range on line 1: weight 1.0"),
        ("A\tB\t0.9\nB\tC\t1_0\n", "not a number"),  # float() would read 10.0
        ("A B 0.9x\nB C 0.8\n", "not a number"),  # was dropped as a "header"
        ("A\tB\tNA\nA\tC\t0.5\n", "not a number on line 1"),  # missing-value marker
        ("X\tY\t0,9\nC\tD\t0.8\n", "not a number on line 1"),  # decimal comma
        ("X\tY\t0.9 # note\nC\tD\t0.8\n", "not a number on line 1"),  # trailing comment
        ("A B 0.9x\nC D 0.8\nD E 0.7\n", "not a number on line 1"),  # endpoints unused later
        ("node1\tnode2\tweight\n", "Only a header line was found"),
        ("A\tB\t0.1234567\nA\tB\t0.12345671\n", "0.1234567 (line 1) vs 0.12345671 (line 2)"),
        ("A\tB\t0.9\nB\tA\t0.2\n", "different weights"),  # last one silently won
    ],
)
def test_invalid_input_is_rejected_with_line_detail(text, fragment):
    with pytest.raises(InputValidationError) as err:
        read_interactions_text(text)
    assert fragment in str(err.value)


def test_zero_weight_message_recommends_thresholding_before_analysis():
    with pytest.raises(InputValidationError) as err:
        read_interactions_text("A\tB\t0.9\nB\tC\t0\nC\tD\t-0.2\nD\tE\t1\n")
    msg = str(err.value)
    zero_part, range_part = msg.split(" | ")
    assert "line 2: weight 0" in zero_part
    assert "confidence threshold" in zero_part and "weight >= 0.5" in zero_part
    # Negative and >= 1 weights are data errors, not low-confidence edges.
    assert "line 3: weight -0.2" in range_part and "line 4: weight 1" in range_part
    assert "threshold" not in range_part


def test_header_is_still_detected():
    frame = read_interactions_text("node1\tnode2\tweight\nA\tB\t0.7\nB\tC\t0.8\n")
    assert frame.values.tolist() == [["A", "B", 0.7], ["B", "C", 0.8]]
    _, report = parse_edge_list("#comment\nnode1,node2,combined_score\nA,B,0.7\n")
    assert report["header"] == ["node1", "node2", "combined_score"]
    # Header labels that start with a sign but not a digit are labels.
    _, report = parse_edge_list("a\tb\t-log10p\nX\tY\t0.5\n")
    assert report["header"] == ["a", "b", "-log10p"]
    # A header label may also be a node name.
    frame, report = parse_edge_list("node1\tnode2\tweight\nnode1\tnode2\t0.5\n")
    assert report["header"] == ["node1", "node2", "weight"] and len(frame) == 1


def test_a_detected_header_is_always_reported():
    payload = analyze_edges_text("A\tB\thigh\nA\tC\t0.5\nC\tD\t0.4\n", iterations=5)
    assert payload["summary"]["input"]["header"] == ["A", "B", "high"]
    assert payload["summary"]["notices"][0].startswith("Line 1 was read as a column header: A | B | high")
    plain = analyze_edges_text("A\tB\t0.5\nB\tC\t0.4\n", iterations=5)
    assert plain["summary"]["notices"] == []


def test_utf8_bom_does_not_create_a_phantom_node():
    payload = analyze_edges_text("\ufeffA\tB\t0.5\nB\tC\t0.4\nA\tC\t0.3\n", iterations=5)
    assert [n["id"] for n in payload["nodes"]] == ["A", "B", "C"]


def _legacy_read_interactions_text(text: str) -> pd.DataFrame:
    """The SPINNER 1.145 reader, verbatim, as the fidelity reference."""
    from io import StringIO

    from wiper.io import normalize_interactions

    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    first = lines[0]
    sep = "\t" if "\t" in first else "," if "," in first else r"\s+"
    fields = first.split("\t" if sep == "\t" else "," if sep == "," else None)
    header = None
    if len(fields) >= 3:
        try:
            float(fields[2])
        except ValueError:
            header = 0
    frame = pd.read_csv(StringIO("\n".join(lines)), sep=sep, header=header, engine="python")
    return normalize_interactions(frame)


VALID_CORPUS = [
    "A\tB\t0.9\nB\tC\t0.8\nA\tC\t0.5\n",
    "node1\tnode2\tweight\nTP53\tMDM2\t0.999\nMDM2\tCDKN1A\t0.75\n",
    "# comment\nA,B,0.9\nB,C,8e-1\nC,D,1E-3\n",
    "A B 0.9\nB   C 0.8\n  C D .5\n",
    "A\tB\t0.9\r\nB\tC\t0.8\r\n",
    '"A","B",0.9\n"B C",D,0.4\n',
    "\ufeffA\tB\t0.5\nB\tC\t0.4\n",
    "A\tB\t0.9\textra\tcols\nB\tC\t0.8\tmore\tcols\n",
    "A\tB\t0.9\nB\tA\t0.9\nC\tC\t0.4\nC\tD\t0.001\nD\tE\t0.999\n",
    "αβ\tγ\t0.7\nγ\tδ-1\t0.6\n",
    "gene1,gene2,combined_score\nP1,P2,0.123456789012345\nP2,P3,+0.5\nP3,P4,.25\n",
]


@pytest.mark.parametrize("text", VALID_CORPUS)
def test_valid_input_reaches_engines_exactly_as_before(text):
    new = read_interactions_text(text)
    old = _legacy_read_interactions_text(text)
    assert new["node_a"].tolist() == old["node_a"].tolist()
    assert new["node_b"].tolist() == old["node_b"].tolist()
    assert np.array_equal(new["weight"].to_numpy(), old["weight"].to_numpy())


def test_node_identifiers_are_kept_verbatim():
    # pandas type inference used to turn "007" into "7.0" and "7157" into "7157.0".
    frame = read_interactions_text("007\t0123\t0.9\n1e5\t42\t0.8\n7157\t4193\t0.7\n")
    nodes = set(frame["node_a"]) | set(frame["node_b"])
    assert nodes == {"007", "0123", "1e5", "42", "7157", "4193"}


def test_quoted_csv_fields_are_unquoted():
    frame = read_interactions_text('"TP53","MDM2",0.9\nMDM2,CDKN1A,0.8\n')
    assert frame.values.tolist() == [["MDM2", "TP53", 0.9], ["CDKN1A", "MDM2", 0.8]]


def test_structural_exclusions_are_reported_not_silent():
    payload = analyze_edges_text(
        "A\tB\t0.9\nB\tC\t0.8\nC\tC\t0.5\nB\tA\t0.9\nC\tD\t0.3\n", iterations=5
    )
    report = payload["summary"]["input"]
    assert report["selfLoopsExcluded"] == {"count": 1, "items": ["C (line 3)"]}
    assert report["repeatedIdenticalPairs"] == {"count": 1, "items": ["A-B (lines 1, 4)"]}
    text = " ".join(payload["summary"]["warnings"])
    assert "self-loop" in text and "more than once" in text


# ---------------------------------------------------------------------------
# Engine fidelity: SPINNER returns exactly what the engines return.
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def ba_text():
    return barabasi_albert(40, 2, 3)


def test_wiper1_and_wiper2_scores_equal_direct_engine_calls(ba_text):
    from wiper.pipeline import run_wiper1, run_wiper2

    iters = 60
    payload = analyze_edges_text(ba_text, iterations=iters, include_novel=True)
    edge_df = read_interactions_text(ba_text)
    for eng, result in (
        ("wiper1", run_wiper1(edge_df, iterations=iters, include_novel=True, device="cpu")),
        ("wiper2", run_wiper2(edge_df, iterations=iters, device="cpu")),
    ):
        frame = result.to_frame()
        assert len(frame) == sum(1 for e in payload["edges"] if e[eng])
        for row in frame.to_dict(orient="records"):
            got = _edge(payload, row["nodeA"], row["nodeB"])[eng]
            assert got["score"] == row[f"UFC[{iters}]"]
            assert got["weight"] == row[f"W[{iters}]"]
            assert got["w0"] == row["W[0]"]
            assert got["rank"] == row[f"UFC[{iters}] Rank"]
            assert got["pvalue"] == row[f"p-value[{iters}]"]


def test_winner_scores_equal_direct_engine_call(ba_text):
    from winner.pipeline import run_winner

    iters = 60
    payload = analyze_edges_text(ba_text, iterations=iters)
    edge_df = read_interactions_text(ba_text)
    nodes = sorted(set(edge_df["node_a"]) | set(edge_df["node_b"]))
    genes = pd.DataFrame({"gene": nodes, "seed_or_expand": ["S"] * len(nodes)})
    inter = edge_df.rename(columns={"node_a": "gene1", "node_b": "gene2"})
    direct = run_winner(genes, inter, max_iter=iters, sigma=0.85).winner_score
    got = np.array([n["winnerWeight"] for n in payload["nodes"]])
    assert [n["id"] for n in payload["nodes"]] == nodes
    assert np.array_equal(got, np.asarray(direct, dtype=np.float64))


# ---------------------------------------------------------------------------
# P0-3: WIPER2 co-path-degree-0 edges are flagged, never re-scored.
# ---------------------------------------------------------------------------


def test_barbell_copath_isolated_edges_are_flagged_and_unmodified():
    from wiper.pathflow import path_usage_matrix
    from wiper.io import build_adjacency
    from wiper.pipeline import run_wiper2

    text = barbell()
    payload = analyze_edges_text(text, iterations=80)
    flagged = {e["id"] for e in payload["edges"] if e["wiper2"]["comparable"] is False}
    assert flagged == {webapp._key("A", "B"), webapp._key("E", "F")}
    assert {e["id"] for e in payload["edges"] if e["wiper2"]["copathIsolated"]} == flagged
    assert any("co-path degree 0" in w for w in payload["summary"]["warnings"])
    # Scores are exactly the engine's (the known ranking anomaly is preserved
    # for the maintainers to decide on, not patched here).
    direct = run_wiper2(read_interactions_text(text), iterations=80, device="cpu").to_frame()
    for row in direct.to_dict(orient="records"):
        assert _edge(payload, row["nodeA"], row["nodeB"])["wiper2"]["score"] == row["UFC[80]"]
    # coPathDegree is the co-path graph degree used by WIPER2.
    nodes, adj = build_adjacency(read_interactions_text(text))
    m = path_usage_matrix(adj, nodes=nodes)
    deg = np.asarray(m.edge_graph.getnnz(axis=1))
    for i, (a, b) in enumerate(zip(m.edges.node_a, m.edges.node_b)):
        assert _edge(payload, a, b)["wiper2"]["coPathDegree"] == int(deg[i])


def test_bypassed_isolated_edges_are_not_flagged_as_incomparable():
    # A-C is bypassed by A-B-C (0.81 > 0.5): path load 0, score 0, consistent.
    payload = analyze_edges_text("A\tB\t0.9\nB\tC\t0.9\nA\tC\t0.5\n", iterations=10)
    ac = _edge(payload, "A", "C")["wiper2"]
    assert ac["copathIsolated"] is True and ac["pathLoad"] == 0.0
    assert ac["comparable"] is True and "note" not in ac
    assert not any(w.startswith("WIPER2:") for w in payload["summary"].get("warnings", []))


# ---------------------------------------------------------------------------
# P0-4 / P0-5: engine failures are attributed correctly, nothing substituted,
# and users are never told to alter their data.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, count",
    [
        (square_near_one(), 4),
        (f"A\tB\t0.9\nB\tC\t{NEAR_ONE!r}\nC\tD\t0.8\n", 1),  # no cycle in the graph needed
    ],
)
def test_near_unit_weight_failure_is_explained_and_not_substituted(text, count):
    payload = analyze_edges_text(text, iterations=10)
    s = payload["summary"]
    assert s["wiper2Available"] is False
    assert all(e["wiper2"] is None for e in payload["edges"])
    assert s["input"]["nearUnitWeightEdges"]["count"] == count
    msg = next(w for w in s["warnings"] if w.startswith("WIPER2"))
    assert "recursion limit" in msg and "cyclic predecessors" in msg
    assert f"has {count} edge(s) with a weight so close to 1" in msg
    assert "No approximate values are substituted" in msg
    assert "break tied" not in " ".join(s["warnings"])  # never advise perturbing the data
    assert s["wiper1Available"] and s["winnerAvailable"]


@pytest.mark.parametrize("cost, flagged, fails", [(4.9e-13, True, True), (5.1e-13, False, False), (1e-12, False, False)])
def test_near_unit_detection_matches_where_wiper2_actually_fails(cost, flagged, fails):
    w = float(np.exp(-cost))
    text = f"A\tB\t0.9\nB\tC\t{w!r}\nC\tD\t0.8\n"
    payload = analyze_edges_text(text, iterations=5)
    assert (payload["summary"]["input"]["nearUnitWeightEdges"]["count"] == 1) is flagged
    assert payload["summary"]["wiper2Available"] is (not fails)


def test_path_cap_on_near_unit_network_says_raising_the_cap_will_not_help():
    payload = analyze_edges_text(square_near_one(), iterations=10, max_paths_per_pair=3)
    msg = next(w for w in payload["summary"]["warnings"] if w.startswith("WIPER2"))
    assert "max_paths_per_pair=3" in msg and "will not help" in msg


def test_recursion_message_for_non_path_engines_does_not_mention_paths(monkeypatch):
    def boom(*args, **kwargs):
        raise RecursionError("maximum recursion depth exceeded")

    monkeypatch.setattr(webapp, "run_wiper1", boom)
    payload = analyze_edges_text("A\tB\t0.9\nB\tC\t0.8\n", iterations=5)
    msg = next(w for w in payload["summary"]["warnings"] if w.startswith("WIPER1"))
    assert "recursion limit" in msg and "path" not in msg


@pytest.mark.parametrize(
    "exc, expected, forbidden",
    [
        (RuntimeError("too many tied shortest paths"), "max_paths_per_pair=77", None),
        (RecursionError("maximum recursion depth exceeded"), "recursion limit", "max_paths_per_pair"),
        (RuntimeError("CUDA error: device lost"), "RuntimeError: CUDA error: device lost", "tied"),
        (MemoryError(), "ran out of memory", "tied"),
    ],
)
def test_engine_failures_are_attributed_precisely(monkeypatch, exc, expected, forbidden):
    def boom(*args, **kwargs):
        raise exc

    monkeypatch.setattr(webapp, "run_wiper2", boom)
    payload = analyze_edges_text("A\tB\t0.9\nB\tC\t0.8\n", iterations=5, max_paths_per_pair=77)
    msg = next(w for w in payload["summary"]["warnings"] if w.startswith("WIPER2"))
    assert expected in msg
    assert "No approximate values are substituted" in msg
    if forbidden:
        assert forbidden not in msg
    assert payload["summary"]["wiper2Available"] is False


def test_path_load_detail_uses_the_requested_path_cap(monkeypatch):
    seen = {}
    real = webapp.path_usage_matrix

    def spy(*args, **kwargs):
        seen.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(webapp, "path_usage_matrix", spy)
    analyze_edges_text("A\tB\t0.9\nB\tC\t0.8\n", iterations=5, max_paths_per_pair=4096)
    assert seen["max_paths_per_pair"] == 4096


# ---------------------------------------------------------------------------
# Provenance: every response records what ran.
# ---------------------------------------------------------------------------


def test_provenance_records_engine_parameters():
    payload = analyze_edges_text("A\tB\t0.9\nB\tC\t0.8\n", iterations=33, max_paths_per_pair=512)
    prov = payload["summary"]["provenance"]
    assert prov["wiper1"]["sigma"] == 0.2 and prov["wiper1"]["iterations"] == 33
    assert prov["wiper2"]["sigma"] == 0.85 and prov["wiper2"]["maxPathsPerPair"] == 512
    assert prov["wiper2"]["tieTolerance"] == 1e-12
    assert prov["winner"]["maxIter"] == 33 and prov["winner"]["propagationSteps"] == 32
    assert set(prov["versions"]) == {"spinner", "wiper", "winner"}
    json.dumps(payload)  # response stays JSON-serialisable


# ---------------------------------------------------------------------------
# The Vercel entry point forwards the same parameters as the local server.
# ---------------------------------------------------------------------------


def test_vercel_handler_forwards_max_paths_per_pair(monkeypatch):
    seen = {}
    stub = types.ModuleType("spinner.webapp")
    stub.analyze_edges_text = lambda text, **kw: seen.update(kw) or {"ok": True}
    monkeypatch.setitem(sys.modules, "spinner.webapp", stub)
    monkeypatch.delenv("UPSTASH_REDIS_REST_URL", raising=False)
    monkeypatch.delenv("KV_REST_API_URL", raising=False)
    spec = importlib.util.spec_from_file_location("spinner_api_analyze_fwd", ROOT / "api" / "analyze.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    body = json.dumps({"text": "A\tB\t0.9", "maxPathsPerPair": 2048}).encode()
    h = object.__new__(mod.handler)
    h.headers = {"Content-Length": str(len(body))}
    h.rfile, h.wfile = io.BytesIO(body), io.BytesIO()
    h.request_version, h.requestline, h.command = "HTTP/1.1", "POST /api/analyze HTTP/1.1", "POST"
    h.client_address = ("127.0.0.1", 0)
    h.do_POST()
    assert seen["max_paths_per_pair"] == 2048
