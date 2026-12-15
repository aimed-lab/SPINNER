"""The page writes network names into HTML only escaped.

Node and edge names come from the network a link carries (#data=, #edges=,
?edges=), so anyone can choose them. Every template that sets innerHTML must
pass them through escapeHtml.
"""

import os
import re

APP = os.path.join(os.path.dirname(__file__), "..", "src", "spinner", "web", "app.js")


def _source():
    with open(APP, encoding="utf-8") as f:
        return f.read()


def test_edge_names_are_escaped_in_the_results_table():
    src = _source()
    assert "${edgeName}" not in src
    assert "${escapeHtml(edgeName)}" in src


def test_detail_lines_escape_label_and_value():
    src = _source()
    assert "div.innerHTML = `<span>${label}</span><strong>${value}</strong>`" not in src
    assert src.count("div.innerHTML = `<span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong>`") == 2


def test_names_in_html_templates_go_through_escapeHtml():
    # Any ${...} in an HTML template that reads a node or edge name must be escaped.
    risky = re.compile(r"\$\{(?!escapeHtml\()([^}]*\b(?:edgeLabel|edgeName|node\.id|edge\.source|edge\.target|item\.name)\b[^}]*)\}")
    found = []
    for n, line in enumerate(_source().splitlines(), 1):
        hits = [m.group(1) for m in risky.finditer(line)]
        # A test such as nodeIds.has(node.id) ? ... reads a name without writing it.
        hits = [h for h in hits if ".has(" not in h]
        if "<" in line and hits:
            found.append(f"app.js:{n}: {line.strip()}")
    assert found == [], "unescaped names in HTML:\n" + "\n".join(found)
