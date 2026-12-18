"""Compare two ``run_panel.py`` captures field by field.

Usage::

    python validation/compare_runs.py BEFORE.json AFTER.json [--markdown OUT.md]

Every numeric score is compared for exact equality (``==``), not within a
tolerance: the integrity fixes must not change any engine output for a valid
input. Differences are listed rather than summarised away.
"""

from __future__ import annotations

import argparse
import json

ENGINE_FIELDS = ("degree", "w0", "ufc0", "score", "weight", "logScore", "rank", "pvalue", "significance", "pathLoad")
NODE_FIELDS = ("degree", "weightedDegree", "winner0", "winner", "winnerWeight", "rank")


def compare(before: dict, after: dict) -> list[dict]:
    rows = []
    for name in sorted(set(before["networks"]) | set(after["networks"])):
        b = before["networks"].get(name, {})
        a = after["networks"].get(name, {})
        row = {"network": name, "diffs": [], "compared": 0}
        if "error" in b or "error" in a:
            row["diffs"].append(f"error before={b.get('error')!r} after={a.get('error')!r}")
            rows.append(row)
            continue
        for key in ("nodeCount", "inputEdgeCount", "edgeCount", "wiper1Available", "wiper2Available", "winnerAvailable"):
            if b["summary"][key] != a["summary"][key]:
                row["diffs"].append(f"summary.{key}: {b['summary'][key]} -> {a['summary'][key]}")
        if set(b["edges"]) != set(a["edges"]):
            row["diffs"].append("edge sets differ")
        for eid in sorted(set(b["edges"]) & set(a["edges"])):
            eb, ea = b["edges"][eid], a["edges"][eid]
            for key in ("rawWeight", "rawRank", "isInput"):
                row["compared"] += 1
                if eb[key] != ea[key]:
                    row["diffs"].append(f"{eid!r}.{key}: {eb[key]} -> {ea[key]}")
            for eng in ("wiper1", "wiper2"):
                mb, ma = eb[eng], ea[eng]
                if (mb is None) != (ma is None):
                    row["diffs"].append(f"{eid!r}.{eng}: {'present' if mb else 'absent'} -> {'present' if ma else 'absent'}")
                    continue
                if mb is None:
                    continue
                for f in ENGINE_FIELDS:
                    if f in mb or f in ma:
                        row["compared"] += 1
                        if mb.get(f) != ma.get(f):
                            row["diffs"].append(f"{eid!r}.{eng}.{f}: {mb.get(f)} -> {ma.get(f)}")
        if set(b["nodes"]) != set(a["nodes"]):
            row["diffs"].append("node sets differ")
        for nid in sorted(set(b["nodes"]) & set(a["nodes"])):
            for f in NODE_FIELDS:
                row["compared"] += 1
                if b["nodes"][nid][f] != a["nodes"][nid][f]:
                    row["diffs"].append(f"node {nid}.{f}: {b['nodes'][nid][f]} -> {a['nodes'][nid][f]}")
        row["warnings_before"] = b["summary"].get("warnings") or []
        row["warnings_after"] = a["summary"].get("warnings") or []
        row["seconds_before"] = b["seconds"]
        row["seconds_after"] = a["seconds"]
        rows.append(row)
    return rows


def to_markdown(rows: list[dict]) -> str:
    out = [
        "| Network | Values compared | Exact differences | Time before (s) | Time after (s) | Warnings before → after |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for r in rows:
        wb = len(r.get("warnings_before", []))
        wa = len(r.get("warnings_after", []))
        out.append(
            f"| {r['network']} | {r['compared']} | {len(r['diffs'])} | "
            f"{r.get('seconds_before', float('nan')):.2f} | {r.get('seconds_after', float('nan')):.2f} | {wb} → {wa} |"
        )
    details = [r for r in rows if r["diffs"]]
    if details:
        out.append("\nDifferences:\n")
        for r in details:
            out.append(f"- **{r['network']}**: " + "; ".join(r["diffs"][:20]))
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("before")
    ap.add_argument("after")
    ap.add_argument("--markdown")
    args = ap.parse_args()
    rows = compare(json.load(open(args.before)), json.load(open(args.after)))
    md = to_markdown(rows)
    print(md)
    if args.markdown:
        with open(args.markdown, "w") as fh:
            fh.write(md + "\n")
    total = sum(len(r["diffs"]) for r in rows)
    print(f"\nTotal exact differences in engine outputs: {total}")


if __name__ == "__main__":
    main()
