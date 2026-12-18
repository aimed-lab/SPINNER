"""Deterministic synthetic networks used to validate SPINNER against the engines.

Every network is generated from a fixed seed with NumPy only, so the panel is
reproducible on any machine without extra dependencies. Weights are rounded to
three decimals, the usual precision of STRING-style confidence scores.
"""

from __future__ import annotations

import numpy as np


def _fmt(edges: list[tuple[str, str, float]]) -> str:
    return "\n".join(f"{a}\t{b}\t{w!r}" if w > 0.999 else f"{a}\t{b}\t{w:.3f}" for a, b, w in edges)


# Valid weights are interaction probabilities, strictly 0 < w < 1. This one is
# valid but so close to 1 that WIPER2's tie tolerance treats it like weight 1.0.
NEAR_ONE = 0.99999999999999


def _const(pairs, w):
    return [(a, b, w) for a, b in pairs]


def barbell() -> str:
    """Two triangles joined by the bridge C-D (the C-108 validation case)."""
    pairs = [("A", "B"), ("B", "C"), ("A", "C"), ("D", "E"), ("E", "F"), ("D", "F"), ("C", "D")]
    return _fmt(_const(pairs, 0.9))


def path4() -> str:
    return _fmt(_const([("A", "B"), ("B", "C"), ("C", "D")], 0.9))


def star6() -> str:
    return _fmt(_const([("H", f"L{i}") for i in range(1, 7)], 0.8))


def two_squares_bridge() -> str:
    sq1 = [("A", "B"), ("B", "C"), ("C", "D"), ("D", "A")]
    sq2 = [("E", "F"), ("F", "G"), ("G", "H"), ("H", "E")]
    return _fmt(_const(sq1 + sq2 + [("C", "E")], 0.85))


def ring_of_cliques(k: int = 4, size: int = 4, seed: int = 3) -> str:
    rng = np.random.default_rng(seed)
    edges = []
    for c in range(k):
        members = [f"C{c}_{i}" for i in range(size)]
        for i in range(size):
            for j in range(i + 1, size):
                edges.append((members[i], members[j], float(np.round(rng.uniform(0.6, 0.95), 3))))
        nxt = f"C{(c + 1) % k}_0"
        edges.append((members[-1], nxt, float(np.round(rng.uniform(0.3, 0.6), 3))))
    return _fmt(edges)


def barabasi_albert(n: int, m: int, seed: int) -> str:
    """Preferential-attachment graph, weights ~ U(0.15, 0.95)."""
    rng = np.random.default_rng(seed)
    edges: list[tuple[int, int]] = []
    targets = list(range(m))
    repeated: list[int] = []
    for new in range(m, n):
        chosen = set()
        for t in targets:
            chosen.add(t)
        for t in chosen:
            edges.append((new, t))
        repeated.extend(chosen)
        repeated.extend([new] * len(chosen))
        targets = []
        while len(targets) < m:
            pick = int(repeated[rng.integers(len(repeated))])
            if pick not in targets:
                targets.append(pick)
    weights = np.round(rng.uniform(0.15, 0.95, len(edges)), 3)
    return _fmt([(f"N{a}", f"N{b}", float(w)) for (a, b), w in zip(edges, weights)])


def erdos_renyi(n: int, p: float, seed: int) -> str:
    rng = np.random.default_rng(seed)
    edges = []
    for i in range(n):
        for j in range(i + 1, n):
            if rng.random() < p:
                edges.append((f"V{i}", f"V{j}", float(np.round(rng.uniform(0.1, 0.99), 3))))
    return _fmt(edges)


def grid_tied(rows: int = 4, cols: int = 4, w: float = 0.8) -> str:
    """Lattice with one shared weight: many tied shortest paths."""
    edges = []
    for r in range(rows):
        for c in range(cols):
            if c + 1 < cols:
                edges.append((f"G{r}_{c}", f"G{r}_{c + 1}", w))
            if r + 1 < rows:
                edges.append((f"G{r}_{c}", f"G{r + 1}_{c}", w))
    return _fmt(edges)


def square_near_one() -> str:
    """Square whose weights are valid but within WIPER2's tie tolerance of 1."""
    return _fmt(_const([("A", "B"), ("B", "C"), ("C", "D"), ("D", "A")], NEAR_ONE))


def triangle_near_one() -> str:
    return _fmt([("A", "B", NEAR_ONE), ("B", "C", 0.9), ("A", "C", 0.9), ("C", "D", 0.8)])


def panel() -> dict[str, str]:
    """Return the full validation panel: name -> tab-delimited edge list."""
    return {
        "barbell": barbell(),
        "path4": path4(),
        "star6": star6(),
        "two_squares_bridge": two_squares_bridge(),
        "ring_of_cliques": ring_of_cliques(),
        "ba_30_s1": barabasi_albert(30, 2, 1),
        "ba_60_s7": barabasi_albert(60, 2, 7),
        "ba_120_s11": barabasi_albert(120, 2, 11),
        "er_40_s5": erdos_renyi(40, 0.1, 5),
        "er_80_s9": erdos_renyi(80, 0.05, 9),
        "grid_tied_4x4": grid_tied(4, 4),
        "square_near_one": square_near_one(),
        "triangle_near_one": triangle_near_one(),
    }
