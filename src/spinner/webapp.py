"""Small local web app for exploring WIPER1 and WIPER2 edge rankings."""

from __future__ import annotations

import argparse
import json
import math
import socket
import sys
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from io import StringIO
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


def _looks_like_header(fields: list[str]) -> bool:
    if len(fields) < 3:
        return False
    try:
        float(fields[2])
    except ValueError:
        return True
    return False


def read_interactions_text(text: str) -> pd.DataFrame:
    """Read an edge list pasted into the web app."""
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not lines:
        raise ValueError("Provide at least one edge with source, target, and weight.")
    sep = _splitter(lines[0])
    fields = lines[0].split("\t" if sep == "\t" else "," if sep == "," else None)
    header = 0 if _looks_like_header(fields) else None
    frame = pd.read_csv(StringIO("\n".join(lines)), sep=sep, header=header, engine="python")
    return normalize_interactions(frame)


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


def _pathflow_debug(edge_df: pd.DataFrame) -> dict[str, dict[str, Any]]:
    nodes, adj = build_wiper_adjacency(edge_df)
    matrices = path_usage_matrix(adj, nodes=nodes)
    out: dict[str, dict[str, Any]] = {}
    degree = np.asarray(matrices.edge_graph.getnnz(axis=1), dtype=np.int64)
    for idx, (a, b) in enumerate(zip(matrices.edges.node_a, matrices.edges.node_b)):
        out[_key(a, b)] = {
            "pathLoad": _clean(matrices.path_load[idx]),
            "coPathDegree": int(degree[idx]),
            "pairCount": int(matrices.pair_count),
        }
    return out


def _winner_node_scores(
    edge_df: pd.DataFrame,
    *,
    iterations: int,
    sigma: float = 0.85,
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


# WIPER2's shortest-path enumeration can blow up on dense / heavily
# tied-weight graphs in more than one way: the per-pair cap raises
# RuntimeError, but the combinatorics can also explode an intermediate
# array first and surface as a (numpy) MemoryError or an OverflowError on
# the array shape. All three mean "this graph is too dense for WIPER2" —
# we treat them identically and degrade gracefully.
_WIPER2_OVERFLOW = (RuntimeError, MemoryError, OverflowError)


def _describe_overflow(exc: Exception) -> str:
    if isinstance(exc, MemoryError):
        return "ran out of memory enumerating tied shortest paths"
    if isinstance(exc, OverflowError):
        return "too many tied shortest paths to enumerate"
    return str(exc)


def analyze_edges_text(
    text: str,
    *,
    iterations: int = 80,
    include_novel: bool = False,
    device: str = "cpu",
    max_paths_per_pair: int = 1024,
) -> dict[str, Any]:
    """Score a pasted edge list with WIPER1 and WIPER2.

    Dense or heavily tied-weight graphs can overwhelm WIPER2's path
    enumeration — via the per-pair cap (``RuntimeError``) or by exploding an
    intermediate array (``MemoryError`` / ``OverflowError``). When that
    happens we still return a usable response — raw edges + WIPER1 + WINNER
    node scores — with ``summary.warnings`` describing what was skipped so
    the frontend can surface it.
    """
    edge_df = read_interactions_text(text)
    if edge_df.empty:
        raise ValueError("No valid non-self edges were found.")

    warnings: list[str] = []

    # WIPER1, WIPER2, and WINNER are each scored independently and guarded:
    # dense / tied-weight graphs can overflow any of the path-based engines,
    # but raw edges plus whichever scores succeed should always come back so
    # the explorer renders something rather than 500-ing the whole request.
    map1: dict[str, dict[str, Any]] = {}
    try:
        wiper1 = run_wiper1(edge_df, iterations=iterations, include_novel=include_novel, device=device)
        map1 = _result_map(wiper1)
    except _WIPER2_OVERFLOW as exc:
        warnings.append(
            f"WIPER1 skipped — {_describe_overflow(exc)}. Raw + WINNER results are "
            "still shown. Try a sparser subnetwork or break tied edge weights."
        )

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
    except _WIPER2_OVERFLOW as exc:
        warnings.append(
            f"WIPER2 skipped — {_describe_overflow(exc)}. Raw + WIPER1 + WINNER "
            "results are still shown. Try a sparser subnetwork or break tied edge weights."
        )

    if map2:
        try:
            path_debug = _pathflow_debug(edge_df)
        except _WIPER2_OVERFLOW as exc:
            warnings.append(f"Path-load detail skipped — {_describe_overflow(exc)}.")

    node_scores: list[dict[str, Any]] = []
    try:
        node_scores = _winner_node_scores(edge_df, iterations=iterations)
    except _WIPER2_OVERFLOW as exc:
        warnings.append(f"WINNER node scores skipped — {_describe_overflow(exc)}.")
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
        if name not in {"index.html", "app.js", "sdd-auth.js", "styles.css"}:
            self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            return
        content_type = {
            ".html": "text/html; charset=utf-8",
            ".js": "text/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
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
