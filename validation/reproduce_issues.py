"""Reproduce the P0 findings on synthetic networks.

Run against any checkout (set PYTHONPATH to its src/). On the pre-fix
baseline (SPINNER 1.145, commit 1ea99b3; WIPER b06bb9d; WINNER 28efa1c) it
shows the defects; on the fixed branch invalid inputs are rejected and the
WIPER2 caveats are reported. Requires networkx and scipy (validation only).
"""
import sys, json, traceback
import numpy as np, pandas as pd
from spinner.webapp import analyze_edges_text, read_interactions_text

def edges_by(payload, eng):
    rows = [(e["source"], e["target"], e[eng]) for e in payload["edges"] if e.get(eng)]
    return sorted(rows, key=lambda r: r[2]["rank"])

def show(title):
    print("\n" + "=" * 70 + "\n" + title + "\n" + "=" * 70)

# --- 1. barbell: WIPER2 co-path-degree-0 inflation
show("P0-A  WIPER2 ranking on barbell (bridge C-D should rank 1)")
barbell = "A B 0.9\nB C 0.9\nA C 0.9\nD E 0.9\nE F 0.9\nD F 0.9\nC D 0.9"
p = analyze_edges_text(barbell, iterations=80)
for eng in ("wiper1", "wiper2"):
    print(eng)
    for a, b, m in edges_by(p, eng):
        extra = f" pathLoad={m.get('pathLoad'):.3f} coPathDeg={m.get('coPathDegree')} W0={m['w0']:.4f}" if eng == "wiper2" else ""
        print(f"  rank {m['rank']}: {a}-{b} score={m['score']:.4f}{extra}")

# --- 2. weight 1.0 edges / unweighted graphs
show("P0-B  WIPER2 on graphs containing weight-1.0 edges")
cases = {
    "square, all 1.0": "A B 1\nB C 1\nC D 1\nD A 1",
    "path, all 1.0": "A B 1\nB C 1\nC D 1",
    "triangle+tail, one 1.0": "A B 1\nB C 0.9\nA C 0.9\nC D 0.8",
    # Valid under 0 < w < 1, but within WIPER2's tie tolerance of 1: still fails.
    "path, one weight 0.99999999999999": "A B 0.9\nB C 0.99999999999999\nC D 0.8",
}
for name, txt in cases.items():
    try:
        p = analyze_edges_text(txt, iterations=20)
        print(f"  {name}: wiper2Available={p['summary']['wiper2Available']} warnings={p['summary'].get('warnings')}")
    except Exception as exc:
        print(f"  {name}: EXCEPTION {type(exc).__name__}: {exc}")
# direct engine call to see the real exception type
from wiper.pipeline import run_wiper2
try:
    run_wiper2(read_interactions_text(cases["square, all 1.0"]), iterations=5, n_jobs=1)
    print("  direct run_wiper2(square 1.0): OK")
except BaseException as exc:
    print(f"  direct run_wiper2(square 1.0): {type(exc).__name__}: {str(exc)[:80]}")

# --- 3. silent input coercion / pruning
show("P0-C  Silent input coercion / pruning")
txt = "A B 0.9\nB C abc\nC D 1.7\nD E -0.4\nA B 0.2\nE F 0\nF G 0.8"
def attempt(label, fn):
    try:
        print(f"  {label} ->", fn())
    except ValueError as exc:
        print(f"  {label} -> REJECTED: {exc}")
attempt("mixed bad weights / duplicate", lambda: read_interactions_text(txt).values.tolist())
attempt("first line 'A B 0.9x'", lambda: read_interactions_text("A B 0.9x\nB C 0.8\nC D 0.7").values.tolist())
attempt("missing weight on line 2", lambda: read_interactions_text("A B 0.9\nB C\nC D 0.7").values.tolist())
attempt("numeric-looking node IDs", lambda: read_interactions_text("007\t0123\t0.9\n7157\t4193\t0.7").values.tolist())
attempt("zero-weight edge C-D (weights must be 0 < w < 1)", lambda: [
    (e["id"], e["rawWeight"], e["wiper1"]) for e in analyze_edges_text("A B 0.9\nB C 0.8\nC D 0", iterations=20)["edges"] if e["id"] == "C\tD"])
attempt("weight exactly 1.0", lambda: read_interactions_text("A B 1.0\nB C 0.8").values.tolist())

# --- 4. iteration override vs engine defaults
show("P0-D  SPINNER iterations=80 vs engine defaults (WIPER 200, WINNER 100)")
from wiper.pipeline import run_wiper1
rng = np.random.default_rng(7)
import networkx as nx
G = nx.barabasi_albert_graph(60, 2, seed=7)
txt4 = "\n".join(f"N{u} N{v} {rng.uniform(0.15, 0.95):.3f}" for u, v in G.edges())
df4 = read_interactions_text(txt4)
from scipy.stats import spearmanr, kendalltau
def topk_overlap(a, b, k=10):
    return len(set(a[:k]) & set(b[:k])) / k
for label, fn, kw in [("WIPER1", run_wiper1, dict(include_novel=False, n_jobs=1)), ("WIPER2", run_wiper2, dict(n_jobs=1))]:
    r80 = fn(df4, iterations=80, **kw).to_frame(); r200 = fn(df4, iterations=200, **kw).to_frame()
    s80 = dict(zip(r80.nodeA + "-" + r80.nodeB, r80["UFC[80]"])); s200 = dict(zip(r200.nodeA + "-" + r200.nodeB, r200["UFC[200]"]))
    keys = sorted(s80); a = [s80[k] for k in keys]; b = [s200[k] for k in keys]
    o80 = list(r80.nodeA + "-" + r80.nodeB); o200 = list(r200.nodeA + "-" + r200.nodeB)
    print(f"  {label}: spearman(80,200)={spearmanr(a,b)[0]:.4f} kendall={kendalltau(a,b)[0]:.4f} top10 overlap={topk_overlap(o80,o200):.2f} max|dUFC|={np.max(np.abs(np.array(a)-np.array(b))):.4g}")

# --- 5. p-value branch inconsistency
show("P0-E  WIPER p-values: low-scoring edges flagged significant?")
from wiper.stats import ranking_pvalues, significance_symbols
x = np.random.default_rng(0).normal(0, 1, 500)  # mode ~ median -> fitted-normal branch
pv = ranking_pvalues(x); sig = significance_symbols(pv)
print(f"  normal branch: below-median values flagged significant: {int((sig[x < 0] != '-').sum())} of {int((x < 0).sum())}; "
      f"lowest value p={pv[np.argmin(x)]:.2e}, highest value p={pv[np.argmax(x)]:.2e}")
x2 = np.r_[np.zeros(30), np.linspace(0.1, 3, 10), [-6.0]]  # mode != median -> empirical branch
print(f"  empirical branch: lowest value p={ranking_pvalues(x2)[-1]:.3f}")
p = analyze_edges_text(txt4, iterations=80)
for eng in ("wiper1", "wiper2"):
    bottom = [e for e in p["edges"] if e[eng] and e[eng]["significance"] in ("*", "**") and e[eng]["logScore"] is not None and e[eng]["logScore"] < 0]
    print(f"  {eng} on BA-60: edges BELOW median flagged significant: {len(bottom)}")

# --- 6. exception attribution
show("P1-F  Engine-failure messages (advice to alter data; tree path with one weight-1.0 edge)")
for name, txt in {"tree path with one 1.0 edge": "A B 0.9\nB C 1.0\nC D 0.8"}.items():
    p = analyze_edges_text(txt, iterations=10)
    print(f"  {name}: wiper2Available={p['summary']['wiper2Available']} warnings={p['summary'].get('warnings')}")
