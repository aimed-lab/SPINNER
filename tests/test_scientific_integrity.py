"""Regression tests for the scientific-integrity fixes (see
docs/SCIENTIFIC_INTEGRITY_REPORT.md). Each test pins one reproduced defect.

The engine-fidelity tests assert *exact* equality with direct WIPER1 / WIPER2 /
WINNER calls: SPINNER must pass engine results through unmodified.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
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
from synthetic_panel import barbell, barabasi_albert, square_all_ones  # noqa: E402


def _edge(payload, a, b):
    key = webapp._key(a, b)
    return next(e for e in payload["edges"] if e["id"] == key)


# ---------------------------------------------------------------------------
# P0-1: the browser must never fabricate scores.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["index.html", "app.js"])
def test_frontend_has_no_client_side_score_synthesis(name):
    source = (ROOT / "src" / "spinner" / "web" / name).read_text(encoding="utf-8")
    assert "window.fetch =" not in source
    assert "localAnalyze(" not in source
    assert "synthesized WIPER" not in source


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
        ("A\tB\t0.9\nB\tC\t1.7\n", "[0, 1]"),  # was clipped to 1.0
        ("A\tB\t0.9\nB\tC\t-0.4\n", "[0, 1]"),  # was clipped to 0.0
        ("A\tB\t0.9\nB\tC\t1_0\n", "not a number"),  # float() would read 10.0
        ("A B 0.9x\nB C 0.8\n", "not a number"),  # was dropped as a "header"
        ("A\tB\t0.9\nB\tA\t0.2\n", "different weights"),  # last one silently won
    ],
)
def test_invalid_input_is_rejected_with_line_detail(text, fragment):
    with pytest.raises(InputValidationError) as err:
        read_interactions_text(text)
    assert fragment in str(err.value)


def test_header_is_still_detected():
    frame = read_interactions_text("node1\tnode2\tweight\nA\tB\t0.7\nB\tC\t0.8\n")
    assert frame.values.tolist() == [["A", "B", 0.7], ["B", "C", 0.8]]
    _, report = parse_edge_list("#comment\nnode1,node2,combined_score\nA,B,0.7\n")
    assert report["header"] == ["node1", "node2", "combined_score"]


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
        "A\tB\t0.9\nB\tC\t0.8\nC\tC\t0.5\nB\tA\t0.9\nC\tD\t0\n", iterations=5
    )
    report = payload["summary"]["input"]
    assert report["selfLoopsExcluded"] == ["C (line 3)"]
    assert report["repeatedIdenticalPairs"] == ["A-B (lines 1, 4)"]
    assert report["zeroWeightEdges"] == ["C-D"]
    text = " ".join(payload["summary"]["warnings"])
    assert "self-loop" in text and "more than once" in text and "weight 0" in text
    zero = _edge(payload, "C", "D")
    assert zero["rawWeight"] == 0.0 and zero["wiper1"] is None and zero["wiper2"] is None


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


def test_unit_weight_cycle_failure_is_explained_and_not_substituted():
    payload = analyze_edges_text(square_all_ones(), iterations=10)
    s = payload["summary"]
    assert s["wiper2Available"] is False
    assert all(e["wiper2"] is None for e in payload["edges"])
    msg = " ".join(s["warnings"])
    assert "WIPER2 not computed" in msg and "weight 1.0" in msg
    assert "too many tied" not in msg
    assert "break tied" not in msg  # never advise perturbing the data
    assert s["wiper1Available"] and s["winnerAvailable"]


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
