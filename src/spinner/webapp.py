"""Small local web app for exploring WIPER1 and WIPER2 edge rankings."""

from __future__ import annotations

import argparse
import csv
import inspect
import json
import math
import re
import socket
import sys
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import PurePosixPath
from typing import Any

import numpy as np
import pandas as pd

from winner.core import initial_score_from_adj
from winner.io import build_adjacency as build_winner_adjacency
from winner.pipeline import run_winner
from wiper.io import build_adjacency as build_wiper_adjacency, normalize_interactions
from wiper.pathflow import path_usage_matrix
from wiper.pipeline import WiperResult, run_wiper1, run_wiper2
from wiper.stats import competition_rank_desc


def _splitter(first_line: str) -> str:
    if "\t" in first_line:
        return "\t"
    if "," in first_line:
        return ","
    return r"\s+"


def _split(line: str, sep: str) -> list[str]:
    """Split one line. Node identifiers are kept as verbatim strings.

    (The previous pandas reader type-inferred node columns, so "007" became
    "7.0" and "7157" became "7157.0"; distinct identifiers could merge.)
    Tab and comma lines honour double-quoted fields, as pandas did.
    """
    if sep in ("\t", ","):
        return [f.strip() for f in next(csv.reader([line], delimiter=sep))]
    return line.split()


def _parse_weight(token: str) -> float | None:
    if "_" in token:  # float() accepts "1_0" == 10.0; treat as malformed
        return None
    try:
        value = float(token)
    except ValueError:
        return None
    return value


# Tokens that mean "value missing" in common exports. A first line whose
# weight field is one of these is a data line with a missing weight, never a
# header.
_MISSING_TOKENS = frozenset({"", "na", "n/a", "nan", "null", "none", "nil", "-", "--", "?", "."})


# A token that starts like a number ("0.9x", "0,9", "1e", ".5a", "-0.3?") is a
# mistyped weight, not a column label ("weight", "-log10p", "combined_score").
_NUMERIC_LIKE = re.compile(r"^[+-]?\.?\d")


def _is_header(first: list[str]) -> bool:
    """Decide whether the first non-comment line is a column header.

    It is a header only if its weight field is not a number, not a
    missing-value marker (``NA``, ``null``, ...) and does not start like a
    number. Otherwise the line is data, and a malformed weight is rejected
    with its line number. A detected header is always reported back to the
    user (``summary.notices``), so a line is never dropped silently.
    """
    if len(first) < 3:
        return False
    token = first[2].strip()
    if _parse_weight(token) is not None:
        return False
    if token.lower() in _MISSING_TOKENS or _NUMERIC_LIKE.match(token):
        return False
    return True


# Example confidence cut-off quoted when zero-weight edges are submitted. A
# weight of 0 means no probability of interaction; PPI data should be filtered
# with a confidence threshold before analysis (lab guidance, Prof. Chen).
SUGGESTED_MIN_WEIGHT = 0.5

# How many offending lines to quote in a validation message.
_MAX_QUOTED = 8
# How many items to list per category in summary.input (counts are exact).
_MAX_LISTED = 50


class InputValidationError(ValueError):
    """The edge list cannot be scored without guessing what the user meant."""


def _quote(items: list[str]) -> str:
    shown = "; ".join(items[:_MAX_QUOTED])
    more = len(items) - _MAX_QUOTED
    return shown + (f"; and {more} more" if more > 0 else "")


def _listing(items: list[str]) -> dict[str, Any]:
    return {"count": len(items), "items": items[:_MAX_LISTED]}


def _wiper2_tie_tolerance() -> float:
    import wiper.pipeline as wiper_pipeline

    default = inspect.signature(wiper_pipeline.run_wiper2).parameters.get("tie_tolerance")
    return float(default.default) if default is not None else 1e-12


def _near_zero_cost(weight: float, tie_tolerance: float) -> bool:
    """True if a there-and-back step over this edge ties in WIPER2.

    WIPER2's cost is ``-log(clip(w, tiny, nextafter(1, 0)))`` (mirrored
    exactly). Going u -> v -> u over the edge adds ``2 * cost``; when that is
    within the tie tolerance, the shortest-path search records v as a tied
    predecessor of u as well as u of v, i.e. a predecessor cycle.
    """
    if weight <= 0.0:
        return False
    upper = float(np.nextafter(1.0, 0.0))
    clipped = min(max(weight, float(np.finfo(np.float64).tiny)), upper)
    return 2.0 * -math.log(clipped) <= tie_tolerance


def parse_edge_list(text: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Validate a pasted edge list and describe exactly what will be scored.

    Returns ``(edge_df, report)``. ``edge_df`` is what the engines receive: it
    is passed through WIPER's own ``normalize_interactions`` exactly as before,
    so a valid input reaches WIPER1, WIPER2 and WINNER unchanged.

    Nothing is coerced. Input that previously was silently rewritten is now
    rejected with the offending line numbers:

    * a missing, non-numeric, NaN or infinite weight (was coerced to 0, which
      silently removed the edge from every engine);
    * a weight that is not strictly between 0 and 1. Weights are interaction
      probabilities, so ``0 < w < 1`` (lab convention, confirmed by Prof.
      Chen). Out-of-range values were previously clipped, and 0 silently
      removed the edge from every engine. For zero weights the message
      recommends filtering the network with a confidence threshold before
      analysis (see ``SUGGESTED_MIN_WEIGHT``); SPINNER itself never filters;
    * the same undirected pair listed with different weights (the last one
      silently won);
    * a malformed first edge (was silently dropped as if it were a header);
      see :func:`_is_header`.

    Structural facts the engines handle by construction are kept, and listed
    in ``report`` / returned as warnings, never dropped silently: self-loops
    (no WIPER/WINNER formulation uses them) and repeated identical pairs.
    """
    if text.startswith("\ufeff"):  # UTF-8 byte-order mark (pandas dropped it too)
        text = text[1:]
    numbered = [
        (no, line.strip())
        for no, line in enumerate(text.splitlines(), start=1)
        if line.strip() and not line.strip().startswith("#")
    ]
    if not numbered:
        raise InputValidationError("Provide at least one edge with source, target, and weight.")
    sep = _splitter(numbered[0][1])
    split_lines = [(no, line, _split(line, sep)) for no, line in numbered]
    header: list[str] | None = None
    header_line: int | None = None
    if _is_header(split_lines[0][2]):
        header = split_lines[0][2]
        header_line = split_lines[0][0]
        split_lines = split_lines[1:]
    if not split_lines:
        raise InputValidationError(
            f"Only a header line was found (line {header_line}: {' | '.join(header or [])}); "
            "provide at least one edge with source, target, and weight."
        )

    errors: dict[str, list[str]] = {"fields": [], "weight": [], "zero": [], "range": [], "name": []}
    rows: list[tuple[str, str, float]] = []
    row_meta: list[tuple[int, str]] = []  # (line number, weight token as written)
    extra_columns = 0
    for no, line, fields in split_lines:
        if len(fields) < 3:
            errors["fields"].append(f"line {no}: {line!r}")
            continue
        if len(fields) > 3:
            extra_columns += 1
        a, b, token = fields[0], fields[1], fields[2]
        if not a or not b:
            errors["name"].append(f"line {no}: {line!r}")
            continue
        weight = _parse_weight(token)
        if weight is None or not math.isfinite(weight):
            errors["weight"].append(f"line {no}: weight {token!r}")
            continue
        if weight == 0.0:
            errors["zero"].append(f"line {no}: weight {token}")
            continue
        if not 0.0 < weight < 1.0:
            errors["range"].append(f"line {no}: weight {token}")
            continue
        rows.append((a, b, weight))
        row_meta.append((no, token))

    messages = []
    if errors["fields"]:
        messages.append(
            "Each line needs node1, node2 and weight; these lines have fewer than three fields: "
            + _quote(errors["fields"])
        )
    if errors["name"]:
        messages.append("Empty node name on " + _quote(errors["name"]))
    if errors["weight"]:
        messages.append("Weights must be finite numbers; not a number on " + _quote(errors["weight"]))
    if errors["zero"]:
        messages.append(
            "A weight of 0 means no probability of interaction, so these edges cannot be "
            "part of the network: " + _quote(errors["zero"]) + ". Filter the network before "
            "analysis with a confidence threshold (for example, keep only edges with weight "
            f">= {SUGGESTED_MIN_WEIGHT}) and resubmit"
        )
    if errors["range"]:
        messages.append(
            "Weights are interaction probabilities and must lie strictly between 0 and 1 "
            "(0 < w < 1); out of range on "
            + _quote(errors["range"])
        )

    seen: dict[tuple[str, str], tuple[float, int, str]] = {}
    conflicts: list[str] = []
    repeats: list[str] = []
    self_loops: list[str] = []
    for (a, b, weight), (no, token) in zip(rows, row_meta):
        if a == b:
            self_loops.append(f"{a} (line {no})")
            continue
        key = (a, b) if a <= b else (b, a)
        if key in seen:
            prev_weight, prev_no, prev_token = seen[key]
            if prev_weight != weight:
                conflicts.append(
                    f"{key[0]}-{key[1]}: {prev_token} (line {prev_no}) vs {token} (line {no})"
                )
            else:
                repeats.append(f"{key[0]}-{key[1]} (lines {prev_no}, {no})")
            continue
        seen[key] = (weight, no, token)
    if conflicts:
        messages.append(
            "The same interaction is listed with different weights; choose one weight per pair: "
            + _quote(conflicts)
        )
    if messages:
        raise InputValidationError(" | ".join(messages))

    tie_tolerance = _wiper2_tie_tolerance()
    near_unit = sorted(
        f"{a}-{b}" for (a, b), (w, _, _) in seen.items() if _near_zero_cost(w, tie_tolerance)
    )
    frame = pd.DataFrame(rows, columns=["node_a", "node_b", "weight"])
    edge_df = normalize_interactions(frame)
    report: dict[str, Any] = {
        "header": header,
        "headerLine": header_line,
        "dataLines": len(rows),
        "edges": len(edge_df),
        "linesWithExtraColumns": extra_columns,
        "selfLoopsExcluded": _listing(self_loops),
        "repeatedIdenticalPairs": _listing(repeats),
        "nearUnitWeightEdges": _listing(near_unit),
    }
    return edge_df, report


def _input_notices(report: dict[str, Any]) -> list[str]:
    """Informational messages about how the input was read (not warnings)."""
    out = []
    if report["header"] is not None:
        out.append(
            f"Line {report['headerLine']} was read as a column header: "
            f"{' | '.join(report['header'])}. If it is an edge, its weight is not a number; "
            "fix it or prefix the line with # to make the choice explicit."
        )
    return out


def _input_warnings(report: dict[str, Any]) -> list[str]:
    out = []
    loops = report["selfLoopsExcluded"]
    if loops["count"]:
        out.append(
            f"{loops['count']} self-loop(s) excluded: WIPER and WINNER are defined on "
            "interactions between two different nodes. " + _quote(loops["items"])
        )
    repeats = report["repeatedIdenticalPairs"]
    if repeats["count"]:
        out.append(
            f"{repeats['count']} interaction(s) listed more than once with the same weight were "
            "counted once: " + _quote(repeats["items"])
        )
    return out


def read_interactions_text(text: str) -> pd.DataFrame:
    """Read and validate an edge list pasted into the web app.

    Raises :class:`InputValidationError` instead of coercing bad values; see
    :func:`parse_edge_list`.
    """
    edge_df, _ = parse_edge_list(text)
    return edge_df


def _key(a: str, b: str) -> str:
    aa, bb = (a, b) if a <= b else (b, a)
    return f"{aa}\t{bb}"


def _clean(value: Any) -> Any:
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        value = float(value)
        return value if math.isfinite(value) else None
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if pd.isna(value):
        return None
    return value


def _result_map(result: WiperResult) -> dict[str, dict[str, Any]]:
    frame = result.to_frame()
    n = result.iterations
    out: dict[str, dict[str, Any]] = {}
    for row in frame.to_dict(orient="records"):
        out[_key(str(row["nodeA"]), str(row["nodeB"]))] = {
            "degree": _clean(row["Degree"]),
            "w0": _clean(row["W[0]"]),
            "ufc0": _clean(row["UFC[0]"]),
            "logUfc0": _clean(row["logUFC[0]"]),
            "rank0": _clean(row["UFC[0] rank"]),
            "pvalue0": _clean(row["p-value[0]"]),
            "significance0": _clean(row["significance[0]"]),
            "score": _clean(row[f"UFC[{n}]"]),
            "weight": _clean(row[f"W[{n}]"]),
            "logScore": _clean(row[f"logUFC[{n}]"]),
            "rank": _clean(row[f"UFC[{n}] Rank"]),
            "pvalue": _clean(row[f"p-value[{n}]"]),
            "significance": _clean(row[f"significance[{n}]"]),
            "extended": row["extended"] == "Yes",
        }
    return out


def _pathflow_debug(edge_df: pd.DataFrame, *, max_paths_per_pair: int) -> dict[str, dict[str, Any]]:
    """Per-edge path load, computed with the same path cap as the WIPER2 run."""
    nodes, adj = build_wiper_adjacency(edge_df)
    matrices = path_usage_matrix(adj, nodes=nodes, max_paths_per_pair=max_paths_per_pair)
    out: dict[str, dict[str, Any]] = {}
    for idx, (a, b) in enumerate(zip(matrices.edges.node_a, matrices.edges.node_b)):
        out[_key(a, b)] = {
            "pathLoad": _clean(matrices.path_load[idx]),
            "pairCount": int(matrices.pair_count),
        }
    return out


# Restart parameter SPINNER passes to WINNER (also recorded in provenance).
_WINNER_SIGMA = 0.85


def _winner_node_scores(
    edge_df: pd.DataFrame,
    *,
    iterations: int,
    sigma: float = _WINNER_SIGMA,
) -> list[dict[str, Any]]:
    nodes = sorted(set(edge_df["node_a"]).union(edge_df["node_b"]))
    genes = pd.DataFrame({"gene": nodes, "seed_or_expand": ["S"] * len(nodes)})
    interactions = edge_df.rename(
        columns={"node_a": "gene1", "node_b": "gene2", "weight": "weight"}
    )
    adj = build_winner_adjacency(nodes, interactions)
    degree = np.count_nonzero(adj > 0, axis=1).astype(np.int64)
    weighted_degree = adj.sum(axis=1).astype(np.float64)
    score0 = initial_score_from_adj(adj)
    winner_result = run_winner(genes, interactions, max_iter=iterations, sigma=sigma)
    score = np.asarray(winner_result.winner_score, dtype=np.float64)
    positive = score[score > 0]
    median = float(np.median(positive)) if positive.size else 1.0
    positive0 = score0[score0 > 0]
    median0 = float(np.median(positive0)) if positive0.size else 1.0
    winner0 = np.divide(score0, median0, out=np.zeros_like(score0), where=median0 > 0)
    winner = np.divide(score, median, out=np.zeros_like(score), where=median > 0)
    ranks = competition_rank_desc(winner)
    return [
        {
            "id": node,
            "degree": int(degree[idx]),
            "weightedDegree": _clean(weighted_degree[idx]),
            "winner0": _clean(winner0[idx]),
            "winnerInitialWeight": _clean(score0[idx]),
            "winner": _clean(winner[idx]),
            "winnerWeight": _clean(score[idx]),
            "logWinner": _clean(np.log2(winner[idx]) if winner[idx] > 0 else np.nan),
            "rank": int(ranks[idx]),
        }
        for idx, node in enumerate(nodes)
    ]


# Failures the path-based engines can raise on hard inputs. Each is reported
# for what it is; no engine result is ever replaced by an approximation.
_ENGINE_FAILURES = (RuntimeError, MemoryError, OverflowError)

# Exact message WIPER raises when a node pair has more tied shortest paths
# than ``max_paths_per_pair`` (wiper.pathflow._enumerate_paths).
_PATH_CAP_MESSAGE = "too many tied shortest paths"

_NOT_SUBSTITUTED = "No approximate values are substituted."


def _near_unit_explanation(count: int) -> str:
    return (
        f"The network has {count} edge(s) with a weight so close to 1 that a "
        "there-and-back step over them costs less than WIPER2's tie tolerance. Such a step "
        "counts as a tied shortest path, so WIPER2's path search can record cyclic "
        "predecessors; whether it does depends on the network and node order. This is a "
        "known WIPER2 engine limitation pending maintainer review "
        "(docs/SCIENTIFIC_INTEGRITY_REPORT.md)"
    )


def _describe_failure(
    engine: str,
    exc: BaseException,
    *,
    max_paths_per_pair: int,
    near_unit_edges: int,
) -> str:
    """Say precisely why ``engine`` produced no result."""
    path_engine = engine.startswith("WIPER2")
    if isinstance(exc, MemoryError):
        reason = "ran out of memory"
    elif isinstance(exc, RecursionError):
        reason = "exceeded Python's recursion limit"
        if path_engine:
            reason += " while enumerating tied shortest paths"
            if near_unit_edges:
                reason += ". " + _near_unit_explanation(near_unit_edges)
    elif isinstance(exc, RuntimeError) and str(exc) == _PATH_CAP_MESSAGE:
        reason = (
            f"at least one node pair has more than max_paths_per_pair={max_paths_per_pair} "
            "tied shortest paths"
        )
        if path_engine and near_unit_edges:
            reason += (
                ". " + _near_unit_explanation(near_unit_edges) + "; in that case the cap is "
                "reached by repeated cyclic paths and raising maxPathsPerPair will not help"
            )
    else:
        reason = f"{type(exc).__name__}: {exc}"
    return f"{engine} not computed — {reason}. {_NOT_SUBSTITUTED}"


def _engine_defaults(func: Any) -> dict[str, Any]:
    return {
        name: param.default
        for name, param in inspect.signature(func).parameters.items()
        if param.default is not inspect.Parameter.empty
    }


def _package_version(dist: str) -> str | None:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version(dist)
    except PackageNotFoundError:
        return None


def _provenance(
    *, iterations: int, include_novel: bool, device: str, max_paths_per_pair: int
) -> dict[str, Any]:
    """Exact engine versions and parameters used, for reproducibility.

    Engine defaults are read from the installed engine signatures rather than
    restated here, so the record cannot drift from the code that ran.
    """
    import winner.pipeline as winner_pipeline
    import wiper.pipeline as wiper_pipeline

    # .get(): a renamed engine parameter must never fail a scored request.
    w1 = _engine_defaults(wiper_pipeline.run_wiper1)
    w2 = _engine_defaults(wiper_pipeline.run_wiper2)
    wn = _engine_defaults(winner_pipeline.run_winner)
    return {
        "versions": {
            "spinner": _package_version("spinner-net"),
            "wiper": _package_version("wiper-net"),
            "winner": _package_version("winner-net"),
        },
        "wiper1": {
            "function": "wiper.pipeline.run_wiper1",
            "sigma": w1.get("sigma"),
            "iterations": iterations,
            "includeNovel": include_novel,
            "maxHops": w1.get("max_hops"),
            "confidenceCutoff": w1.get("confidence_cutoff"),
            "device": device,
        },
        "wiper2": {
            "function": "wiper.pipeline.run_wiper2",
            "sigma": w2.get("sigma"),
            "iterations": iterations,
            "pairWeight": w2.get("pair_weight"),
            "shareMode": w2.get("share_mode"),
            "initialScore": w2.get("initial_score"),
            "tieTolerance": w2.get("tie_tolerance"),
            "maxPathsPerPair": max_paths_per_pair,
            "device": device,
        },
        "winner": {
            "function": "winner.pipeline.run_winner",
            "sigma": _WINNER_SIGMA,
            "maxIter": iterations,
            # WINNER (MATLAB parity) performs max_iter - 1 propagation steps.
            "propagationSteps": max(0, iterations - 1),
            "allNodesSeeded": True,
            "displayedScore": "final WINNER score / median positive final score",
            "engineSigmaDefault": wn.get("sigma"),
        },
    }


_COPATH_NOTE = (
    "co-path degree 0: this edge shares no shortest path with any other edge, so "
    "WIPER2 starts it from its path load instead of the WINNER wdeg^2/deg score used "
    "for connected edges, and restart propagation leaves that value unchanged. Its "
    "WIPER2 score is not on the same scale as other edges' scores; compare its rank "
    "with caution."
)


def analyze_edges_text(
    text: str,
    *,
    iterations: int = 80,
    include_novel: bool = False,
    device: str = "cpu",
    max_paths_per_pair: int = 1024,
) -> dict[str, Any]:
    """Score a pasted edge list with WIPER1, WIPER2 and WINNER.

    Input is validated first (:func:`parse_edge_list`); invalid input raises
    :class:`InputValidationError` rather than being coerced.

    Each engine is run unmodified with the parameters recorded in
    ``summary.provenance``. If an engine fails (e.g. too many tied shortest
    paths, memory) its results are omitted, never approximated, and
    ``summary.warnings`` states the actual cause. Scores are passed through
    exactly as the engines return them; SPINNER only adds annotations (such as
    WIPER2's co-path-degree-0 flag), never adjusts values.
    """
    edge_df, input_report = parse_edge_list(text)
    if edge_df.empty:
        raise InputValidationError("No valid non-self edges were found.")

    warnings: list[str] = _input_warnings(input_report)
    near_unit_edges = input_report["nearUnitWeightEdges"]["count"]

    def failed(engine: str, exc: BaseException) -> None:
        warnings.append(
            _describe_failure(
                engine,
                exc,
                max_paths_per_pair=max_paths_per_pair,
                near_unit_edges=near_unit_edges,
            )
        )

    # Each engine is scored independently; one engine failing never blocks the
    # others, and its absence is reported via *Available flags and warnings.
    map1: dict[str, dict[str, Any]] = {}
    try:
        wiper1 = run_wiper1(edge_df, iterations=iterations, include_novel=include_novel, device=device)
        map1 = _result_map(wiper1)
    except _ENGINE_FAILURES as exc:
        failed("WIPER1", exc)

    map2: dict[str, dict[str, Any]] = {}
    path_debug: dict[str, dict[str, Any]] = {}
    try:
        wiper2 = run_wiper2(
            edge_df,
            iterations=iterations,
            device=device,
            max_paths_per_pair=max_paths_per_pair,
        )
        map2 = _result_map(wiper2)
    except _ENGINE_FAILURES as exc:
        failed("WIPER2", exc)

    if map2:
        try:
            path_debug = _pathflow_debug(edge_df, max_paths_per_pair=max_paths_per_pair)
        except _ENGINE_FAILURES as exc:
            failed("WIPER2 path-load detail", exc)
        not_comparable = 0
        for m2 in map2.values():
            # WIPER2's "Degree" is the edge's degree in the co-path graph WP @ WP.T.
            m2["coPathDegree"] = m2["degree"]
            m2["copathIsolated"] = m2["degree"] == 0
            # For a co-path-isolated edge WIPER2's initial score W[0] is its path
            # load. If that is 0 the edge carries no shortest-path flow and scores
            # 0, consistently. If it is positive, the score is on a different
            # scale from connected edges (see _COPATH_NOTE).
            m2["comparable"] = not (m2["copathIsolated"] and (m2["w0"] or 0) > 0)
            if not m2["comparable"]:
                m2["note"] = _COPATH_NOTE
                not_comparable += 1
        if not_comparable:
            warnings.append(
                f"WIPER2: {not_comparable} of {len(map2)} edges carry shortest-path flow but "
                "share no shortest path with any other edge (co-path degree 0). Their WIPER2 "
                "scores are reported unmodified, but they keep their path load as score while "
                "the other edges start from the WINNER wdeg^2/deg score, so their WIPER2 ranks "
                "are not directly comparable with other edges'. These edges are marked "
                "comparable=false."
            )

    node_scores: list[dict[str, Any]] = []
    try:
        node_scores = _winner_node_scores(edge_df, iterations=iterations)
    except _ENGINE_FAILURES as exc:
        failed("WINNER", exc)
    raw_rank = edge_df["weight"].rank(method="min", ascending=False).astype(int).to_numpy()
    raw: dict[str, dict[str, Any]] = {}
    nodes: set[str] = set()
    for idx, row in enumerate(edge_df.itertuples(index=False)):
        k = _key(row.node_a, row.node_b)
        raw[k] = {"weight": float(row.weight), "rank": int(raw_rank[idx])}
        nodes.update([row.node_a, row.node_b])
    for k in set(map1) | set(map2):
        a, b = k.split("\t")
        nodes.update([a, b])

    edges: list[dict[str, Any]] = []
    for k in sorted(set(raw) | set(map1) | set(map2)):
        a, b = k.split("\t")
        m1 = map1.get(k)
        m2 = map2.get(k)
        debug = path_debug.get(k, {})
        if m2 is not None:
            m2 = {**m2, **debug}
        edges.append(
            {
                "id": k,
                "source": a,
                "target": b,
                "rawWeight": raw.get(k, {}).get("weight"),
                "rawRank": raw.get(k, {}).get("rank"),
                "isInput": k in raw,
                "extended": bool(m1 and m1.get("extended")),
                "wiper1": m1,
                "wiper2": m2,
            }
        )

    summary: dict[str, Any] = {
        "nodeCount": len(nodes),
        "inputEdgeCount": len(edge_df),
        "edgeCount": len(edges),
        "iterations": iterations,
        "includeNovel": include_novel,
        "wiper1Available": bool(map1),
        "wiper2Available": bool(map2),
        "winnerAvailable": bool(node_scores),
        "input": input_report,
        "notices": _input_notices(input_report),
        "provenance": _provenance(
            iterations=iterations,
            include_novel=include_novel,
            device=device,
            max_paths_per_pair=max_paths_per_pair,
        ),
    }
    if warnings:
        summary["warnings"] = warnings
    return {
        "nodes": sorted(node_scores, key=lambda item: item["id"]),
        "edges": edges,
        "summary": summary,
    }


class WiperWebHandler(BaseHTTPRequestHandler):
    server_version = "SpinnerWeb/0.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
        self.send_response(int(status))
        self.send_header("Content-Type", content_type)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802
        path = PurePosixPath(self.path.split("?", 1)[0])
        name = "index.html" if str(path) in {"/", "/index.html"} else path.name
        if name not in {"index.html", "app.js", "styles.css", "whatsnew.json"}:
            self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            return
        content_type = {
            ".html": "text/html; charset=utf-8",
            ".js": "text/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".json": "application/json; charset=utf-8",
        }.get(path.suffix or ".html", "application/octet-stream")
        data = resources.files("spinner").joinpath("web", name).read_bytes()
        self._send(HTTPStatus.OK, data, content_type)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._send(HTTPStatus.NO_CONTENT, b"", "text/plain; charset=utf-8")

    def do_POST(self) -> None:  # noqa: N802
        if self.path.split("?", 1)[0] != "/api/analyze":
            self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            return
        size = int(self.headers.get("Content-Length", "0"))
        try:
            payload = json.loads(self.rfile.read(size).decode("utf-8"))
            result = analyze_edges_text(
                str(payload.get("text", "")),
                iterations=int(payload.get("iterations", 80)),
                include_novel=bool(payload.get("includeNovel", False)),
                device=str(payload.get("device", "cpu")),
                max_paths_per_pair=int(payload.get("maxPathsPerPair", 1024)),
            )
        except Exception as exc:  # pragma: no cover - exercised by browser
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        self._json(HTTPStatus.OK, result)


def _raise_recursion_headroom() -> None:
    """Give WIPER path enumeration more room before the per-pair cap kicks in.

    WIPER2 path recursion can run deep on mid-size graphs. Raise the Python
    recursion limit and, where the platform allows, enlarge the C stack of
    the request-handler threads so deep-but-bounded recursion completes
    instead of segfaulting. The ``max_paths_per_pair`` cap in
    ``analyze_edges_text`` still backstops pathological tied-weight graphs.
    """
    sys.setrecursionlimit(60000)
    try:
        threading.stack_size(256 * 1024 * 1024)
    except (ValueError, RuntimeError):
        pass


class _HTTPServerV6(ThreadingHTTPServer):
    address_family = socket.AF_INET6


def _warm_up_engines() -> None:
    """Pre-compile the numba-jitted WIPER/WINNER kernels in the background.

    The first ``/api/analyze`` after a cold start otherwise pays a ~30-40s
    one-time JIT compile, during which the explorer canvas sits blank. Running a
    tiny throwaway analysis on a daemon thread at boot compiles those kernels
    while the server is already accepting connections, so the first real page
    load is fast. Network-only and best-effort — any failure is swallowed.
    """
    try:
        analyze_edges_text("A\tB\t0.9\nB\tC\t0.8\nA\tC\t0.4\nC\tD\t0.7", iterations=40)
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    _raise_recursion_headroom()
    parser = argparse.ArgumentParser(description="Run the local SPINNER web explorer")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host")
    parser.add_argument("--port", type=int, default=8765, help="Bind port")
    args = parser.parse_args(argv)

    # For loopback, bind BOTH IPv4 127.0.0.1 and IPv6 ::1 so that
    # http://localhost works regardless of how the OS resolves it (macOS prefers
    # ::1, and an IPv4-only bind would refuse that connection → a blank page).
    # Loopback-only: no LAN exposure. Any explicit non-loopback host binds once.
    loopback = {"127.0.0.1", "localhost", "::1", ""}
    if args.host in loopback:
        binds = [(ThreadingHTTPServer, "127.0.0.1"), (_HTTPServerV6, "::1")]
    else:
        binds = [(ThreadingHTTPServer, args.host)]

    servers = []
    for cls, addr in binds:
        try:
            servers.append(cls((addr, args.port), WiperWebHandler))
        except OSError as exc:  # e.g. IPv6 unavailable on this host
            print(f"  (skipped {addr}:{args.port} — {exc})")
    if not servers:
        print(f"Failed to bind {args.host}:{args.port}")
        return 1

    shown = "127.0.0.1" if args.host in loopback else args.host
    print(f"Serving SPINNER web explorer at http://{shown}:{args.port}")
    if args.host in loopback and len(servers) > 1:
        print(f"  (also http://localhost:{args.port})")

    # Compile the scoring kernels in the background so the first request is fast.
    print("Warming scoring engines in background…")
    threading.Thread(target=_warm_up_engines, daemon=True, name="spinner-warmup").start()

    # Serve every bound socket; extras on daemon threads, the first inline.
    for extra in servers[1:]:
        threading.Thread(target=extra.serve_forever, daemon=True).start()
    try:
        servers[0].serve_forever()
    except KeyboardInterrupt:
        return 130
    finally:
        for srv in servers:
            srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
