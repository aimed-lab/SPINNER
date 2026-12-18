"""Run the synthetic panel through ``spinner.webapp.analyze_edges_text``.

Usage::

    python validation/run_panel.py OUT.json [--iterations 80]

Point ``PYTHONPATH`` at a different checkout's ``src`` to capture another
version (e.g. the pre-change baseline) with the same harness.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))

import spinner  # noqa: E402
from spinner.webapp import analyze_edges_text  # noqa: E402
from synthetic_panel import panel  # noqa: E402

FIELDS = ("degree", "w0", "ufc0", "score", "weight", "logScore", "rank", "pvalue", "significance", "pathLoad", "coPathDegree")


def capture(iterations: int) -> dict:
    out = {"spinner_module": os.path.abspath(spinner.__file__), "iterations": iterations, "networks": {}}
    for name, text in panel().items():
        t0 = time.perf_counter()
        try:
            payload = analyze_edges_text(text, iterations=iterations)
        except Exception as exc:  # recorded, not hidden
            out["networks"][name] = {"error": f"{type(exc).__name__}: {exc}", "seconds": time.perf_counter() - t0}
            continue
        seconds = time.perf_counter() - t0
        edges = {}
        for e in payload["edges"]:
            rec = {"rawWeight": e["rawWeight"], "rawRank": e["rawRank"], "isInput": e["isInput"]}
            for eng in ("wiper1", "wiper2"):
                m = e.get(eng)
                rec[eng] = None if m is None else {k: m.get(k) for k in FIELDS if k in m}
            edges[e["id"]] = rec
        nodes = {n["id"]: {k: n.get(k) for k in ("degree", "weightedDegree", "winner0", "winner", "winnerWeight", "rank")} for n in payload["nodes"]}
        s = payload["summary"]
        out["networks"][name] = {
            "seconds": seconds,
            "summary": {k: s.get(k) for k in ("nodeCount", "inputEdgeCount", "edgeCount", "wiper1Available", "wiper2Available", "winnerAvailable", "warnings")},
            "edges": edges,
            "nodes": nodes,
        }
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--iterations", type=int, default=80)
    args = ap.parse_args()
    data = capture(args.iterations)
    with open(args.out, "w") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
    print(f"wrote {args.out} using {data['spinner_module']}")


if __name__ == "__main__":
    main()
