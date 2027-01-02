"""SPINNER in the one SDD connector (aimed-lab/sdd-console, docs/ai-connector.md, decisions D-100 and D-132).

An MCP server that only SDD Console can call (api/connector.py), for people SPINNER is open to, and that
only reads. The console signs every call for this one address and names the SDD account that asks (its
Keycloak ``sub``, never an e-mail). Whether SPINNER is open to that account is the console's rule too, and
is asked on every request.

The scores are those of the SPINNER page: ``analyze_edges_text`` runs the real WIPER and WINNER engines and
nothing is approximated. No AI, no credits, and a network that is sent in is not kept. The engines take
seconds to load, so nothing here imports them until a tool needs them: a list of tools must come at once.
"""

from __future__ import annotations

import base64
import heapq
import json
import math
import pathlib
import sys
import time
from typing import Any, Callable, Optional

from spinner.sdd_connector import Say, make_connector
from spinner.sdd_network import PERSON_S, RETRY_S, SddNetwork

SITE = "https://spinner.smartdrugdiscovery.org/"
#: Exactly as in SDD Console (Admin > AI tools). A constant: a statement made for any other address must never do here.
ADDRESS = SITE + "api/connector"
#: An answer about a person is good for this long when the console can't be asked again. After that nobody is let in on it.
WITHIN_S = 15 * 60
#: As many as the function scores with time to spare (api/connector.py may take 60 seconds).
MAX_EDGES = 2000
MAX_TEXT = 100_000
#: A longer network doesn't go in a link: an AI tool has to write the link out without a slip.
LINK_TEXT = 1200
PAGE = 12_000
DOCS = pathlib.Path(__file__).resolve().parents[2] / "docs"
GUIDES = {"methods": "METHODS.md", "glossary": "GLOSSARY.md", "user_guide": "USER_GUIDE.md"}

INSTRUCTIONS = """SDD SPINNER scores a network of interactions, such as proteins that bind each other, by its shape. WINNER ranks the nodes. WIPER1 and WIPER2 rank the edges: how much runs through an interaction, not only how sure it is.
Give score_network the whole network as an edge list: one interaction a line, two names and a weight. A weight is the probability of the interaction, above 0 and below 1. Use weights from a source, such as STRING's combined score divided by 1000. Never make weights or interactions up; if the person has no network, say what is needed. Filter it by a confidence cut-off first and say which.
SPINNER keeps nothing, so send the network again with every call.
A rank holds only within the network that was sent: another cut-off or another neighbourhood gives other ranks. A high rank is a place in the network, not evidence that a target works. Repeat the warnings that come with an answer."""


class Members(SddNetwork):
    """Who SPINNER is open to. The page may go on by the console's last answer; here one older than WITHIN_S is none at all."""

    def __init__(self, *args: Any, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self._told: dict = {}  # account -> (open to them, told at, ask again at)

    def open_to(self, account: str) -> Optional[bool]:
        known, at, due = self._told.get(account, (None, -math.inf, -math.inf))
        if self._now() >= due:
            # When an answer was told is kept here, so the class above always asks.
            self._people.pop(account, None)
            said = super().open_to(account)
            known, at = (said, self._now()) if said is not None else (known, at)
            due = self._now() + (PERSON_S if said is not None else RETRY_S)
            if len(self._told) > 10_000:
                self._told.clear()
            self._told[account] = (known, at, due)
        return known if self._now() - at <= WITHIN_S else None


# ── the network that is sent in ─────────────────────────────────────────────


def _read(edges: str):
    """The edge list as SPINNER reads it, or what is wrong with it in the page's own words."""
    from spinner.webapp import InputValidationError, _input_notices, _input_warnings, parse_edge_list

    if edges.count("\n") > 3 * MAX_EDGES:
        raise Say(f"That is a lot of lines. This takes networks of up to {MAX_EDGES:,} interactions: raise the confidence cut-off, or use SPINNER itself, {SITE}")
    try:
        frame, report = parse_edge_list(edges)
    except InputValidationError as e:
        raise Say(str(e)) from None
    if frame.empty:
        raise Say("No interaction between two different nodes was found.")
    if len(frame) > MAX_EDGES:
        raise Say(f"The network has {len(frame):,} interactions. This takes up to {MAX_EDGES:,}: raise the confidence cut-off, or use SPINNER itself, {SITE}")
    return frame, _input_notices(report) + _input_warnings(report)


def _link(edges: str, **options: Any) -> dict:
    """The address that opens this network in SPINNER. The network is in the part after #, which a browser doesn't send."""
    if len(edges) > LINK_TEXT:
        return {"link": SITE, "link_note": "The network is too long for a link: paste it into SPINNER to see it."}
    data = json.dumps({"text": edges, **options}, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return {"link": f"{SITE}#data={base64.urlsafe_b64encode(data).decode().rstrip('=')}"}


def _round(x: Any) -> Any:
    return float(f"{x:.4g}") if isinstance(x, float) else x


def _find(nodes, name: str) -> str:
    """A node by its name: as written, else the only one that differs in capitals alone."""
    name = name.strip()
    if name in nodes:
        return name
    near = [n for n in nodes if n.lower() == name.lower()]
    if len(near) == 1:
        return near[0]
    raise Say(f"{name} isn't in this network.")


# ── the tools ───────────────────────────────────────────────────────────────

_RANK = {"wiper2": ("wiper2", "rank"), "wiper1": ("wiper1", "rank"), "weight": (None, "rawRank")}


def _rank(edge: dict, by: str) -> Optional[int]:
    part, key = _RANK[by]
    holder = edge if part is None else edge[part]
    return holder[key] if holder else None


def _edge_row(e: dict) -> dict:
    w1, w2 = e["wiper1"], e["wiper2"]
    row = {"edge": [e["source"], e["target"]], "weight": e["rawWeight"], "weight_rank": e["rawRank"]}
    if w1:
        row.update(wiper1_rank=w1["rank"], wiper1_score=_round(w1["score"]))
    if w2:
        row.update(wiper2_rank=w2["rank"], wiper2_score=_round(w2["score"]))
        if not w2["comparable"]:
            row["wiper2_not_comparable"] = True
    return row


def _node_row(n: dict) -> dict:
    return {"node": n["id"], "winner_rank": n["rank"], "winner_score": _round(n["winner"]), "edges": n["degree"]}


def score_network(args: dict, _ctx: Any = None) -> dict:
    edges, by, top = args["edges"], args.get("rank_by", "wiper2"), args.get("top", 15)
    novel = args.get("suggest_edges", False)
    _read(edges)
    from spinner.webapp import analyze_edges_text

    out = analyze_edges_text(edges, include_novel=novel)
    summary = out["summary"]
    given = [e for e in out["edges"] if e["isInput"]]
    # An engine that gave nothing isn't stood in for: the order is then the weights', and it says so.
    if by != "weight" and not summary[f"{by}Available"]:
        by = "weight"
    ranked = sorted((e for e in given if _rank(e, by) is not None), key=lambda e: (_rank(e, by), e["rawRank"], e["id"]))
    nodes = sorted(out["nodes"], key=lambda n: (n["rank"], n["id"]))
    answer: dict = {
        "nodes": summary["nodeCount"],
        "edges": summary["inputEdgeCount"],
        "warnings": summary.get("warnings", []) + summary["notices"],
        "edges_ranked_by": by,
        "top_edges": [_edge_row(e) for e in ranked[:top]],
        "top_nodes": [_node_row(n) for n in nodes[:top]],
    }
    if by != "weight":
        # What the shape of the network says that the weights alone don't.
        moved = sorted((e for e in ranked if by != "wiper2" or e["wiper2"]["comparable"]), key=lambda e: _rank(e, by) - e["rawRank"])
        n = min(5, top)
        answer["higher_than_their_weight"] = [_edge_row(e) for e in moved[:n] if _rank(e, by) < e["rawRank"]]
        answer["lower_than_their_weight"] = [_edge_row(e) for e in moved[::-1][:n] if _rank(e, by) > e["rawRank"]]
    if args.get("nodes"):
        known = {n["id"]: n for n in out["nodes"]} or {x: None for e in given for x in (e["source"], e["target"])}
        names = list(dict.fromkeys(_find(known, name) for name in args["nodes"]))
        answer["asked_about"] = [
            {**(_node_row(known[name]) if known[name] else {"node": name}), "its_edges": [_edge_row(e) for e in ranked if name in (e["source"], e["target"])][:20]}
            for name in names
        ]
    if novel:
        new = sorted((e for e in out["edges"] if not e["isInput"] and e["wiper1"]), key=lambda e: (e["wiper1"]["rank"], e["id"]))
        answer["suggested_edges"] = [{"edge": [e["source"], e["target"]], "wiper1_rank": e["wiper1"]["rank"], "wiper1_score": _round(e["wiper1"]["score"])} for e in new[:top]]
        answer["suggested_total"] = len(new)
    made = summary["provenance"]
    answer["made_with"] = {
        "wiper": made["versions"]["wiper"], "winner": made["versions"]["winner"], "iterations": summary["iterations"],
        "sigma": {k: made[k]["sigma"] for k in ("wiper1", "wiper2", "winner")},
    }
    answer["note"] = (
        "Rank 1 is the highest. Ranks hold within this network only. WIPER1 and WIPER2 scores aren't on one scale, and a WINNER score is relative to the median node (1). "
        "The engines' p-values are left out: for WIPER they can mark the lowest scores as significant (see the methods guide), so don't call an edge significant."
    )
    if novel:
        answer["note"] += " Suggested edges come from the network's shape alone: they are questions to check, not interactions that were seen. They count in the WIPER1 ranks here, so those differ from a run without them."
    answer.update(_link(edges, **({"includeNovel": True} if novel else {})))
    return answer


def find_route(args: dict, _ctx: Any = None) -> dict:
    frame, said = _read(args["edges"])
    by = args.get("by", "weight")
    links: dict = {}
    for a, b, w in zip(frame["node_a"], frame["node_b"], frame["weight"]):
        links.setdefault(a, {})[b] = links.setdefault(b, {})[a] = float(w)
    start, end = _find(links, args["from_node"]), _find(links, args["to_node"])
    if start == end:
        raise Say("Give two different nodes.")
    # By weight: the path whose interactions are most likely all there, if each is independent. SPINNER's page also plans by WIPER weights.
    # Those aren't probabilities: most are above 1, where the page caps them, so a route by them is mostly one with the fewest steps.
    cost: Callable[[float], float] = (lambda w: -math.log(w)) if by == "weight" else (lambda _w: 1.0)
    best, back, queue = {start: (0.0, 0)}, {}, [((0.0, 0), start)]
    while queue:
        far, node = heapq.heappop(queue)
        if node == end:
            break
        if far > best[node]:
            continue
        for other, w in links[node].items():
            # Among paths that cost the same, the one with fewer steps.
            step = (far[0] + cost(w), far[1] + 1)
            if step < best.get(other, (math.inf, 0)):
                best[other], back[other] = step, node
                heapq.heappush(queue, (step, other))
    if end not in back:
        return {"found": False, "note": f"Nothing connects {start} and {end} in this network.", "warnings": said}
    path = [end]
    while path[0] != start:
        path.insert(0, back[path[0]])
    weights = [links[a][b] for a, b in zip(path, path[1:])]
    return {
        "found": True, "by": by, "steps": len(weights), "path": path, "weights": weights,
        "probability_all_hold": _round(math.prod(weights)), "weakest_step": min(weights), "warnings": said,
        "note": "One best route; others may be as good. probability_all_hold multiplies the weights as if the interactions were independent. A route is a lead, not a mechanism.",
        **_link(args["edges"]),
    }


def read_guide(args: dict, _ctx: Any = None) -> dict:
    name, part = GUIDES[args["guide"]], args.get("part", 1)
    parts = [""]
    for line in (DOCS / name).read_text(encoding="utf-8").splitlines():
        if parts[-1] and len(parts[-1]) + len(line) > PAGE:
            parts.append("")
        parts[-1] += line + "\n"
    if part > len(parts):
        raise Say(f"This guide has {len(parts)} part{'' if len(parts) == 1 else 's'}.")
    return {"guide": args["guide"], "part": part, "parts": len(parts), "text": parts[part - 1], "link": f"https://github.com/aimed-lab/SPINNER/blob/main/docs/{name}"}


_EDGES = {
    "type": "string", "minLength": 3, "maxLength": MAX_TEXT,
    "description": f"The whole network, up to {MAX_EDGES:,} interactions, one a line: first node, second node and weight, with a tab, comma or space between. The weight is the probability of the interaction, above 0 and below 1. Example: TP53,MDM2,0.999",
}
_NODE = {"type": "string", "minLength": 1, "maxLength": 100}

TOOLS = [
    {
        "name": "score_network", "title": "Score a network",
        "description": "Ranks the edges of a network by how much runs through them (WIPER1, WIPER2) and its nodes by importance (WINNER), and shows which edges matter more or less than their weight alone says.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "edges": _EDGES,
                "rank_by": {"type": "string", "enum": list(_RANK), "description": "What the edges are ordered by; every row has all three ranks. wiper2, unless you say: the flow along the shortest paths between all pairs. wiper1 is the original method, weighted in-path traversal. weight is the input's own."},
                "top": {"type": "integer", "minimum": 1, "maximum": 100, "description": "How many edges and nodes to show, 15 unless you say"},
                "nodes": {"type": "array", "maxItems": 20, "items": _NODE, "description": "Also show these nodes with their edges, wherever they rank"},
                "suggest_edges": {"type": "boolean", "description": "Also let WIPER1 propose interactions that aren't in the list, up to a tenth as many as it has"},
            },
            "required": ["edges"],
        },
        "run": score_network,
    },
    {
        "name": "find_route", "title": "Find a route in a network",
        "description": "The best path between two nodes of a network: the one whose interactions are likeliest to hold together, or the one with the fewest steps.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "edges": _EDGES,
                "from_node": {**_NODE, "description": "Where it starts"},
                "to_node": {**_NODE, "description": "Where it ends"},
                "by": {"type": "string", "enum": ["weight", "steps"], "description": "weight, unless you say: the highest product of the weights. steps: the fewest interactions."},
            },
            "required": ["edges", "from_node", "to_node"],
        },
        "run": find_route,
    },
    {
        "name": "read_guide", "title": "Read a SPINNER guide",
        "description": "SPINNER's own guides. methods: what WIPER1, WIPER2 and WINNER do, what the weights must be, the papers to cite and the known limitations. glossary: every term. user_guide: how to use SPINNER's page.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "guide": {"type": "string", "enum": list(GUIDES), "description": "Which guide"},
                "part": {"type": "integer", "minimum": 1, "maximum": 20, "description": "Which part of a long guide, 1 unless you say"},
            },
            "required": ["guide"],
        },
        "run": read_guide,
    },
]

_connector = make_connector(name="sdd-spinner", title="SDD SPINNER", version="1.0.0", instructions=INSTRUCTIONS, tools=TOOLS, max_body=2 * MAX_TEXT)


def _note(error: BaseException, where: str) -> None:
    """Where it went wrong, never what was asked: an error's own words could repeat it."""
    at = error.__traceback__
    while at is not None and at.tb_next is not None:
        at = at.tb_next
    place = f" {pathlib.Path(at.tb_frame.f_code.co_filename).name}:{at.tb_lineno}" if at is not None else ""
    print(f"[connector] {where} failed ({type(error).__name__}){place}", file=sys.stderr, flush=True)


def answer(method: str, authorization: Optional[str], read_body: Callable[[int], bytes], *, network: SddNetwork, **kit: Any):
    """(status, headers, body) for one request to ADDRESS. ``network``: a Members. ``kit``: for tests."""
    return _connector(method, authorization, read_body, address=ADDRESS, member=network.open_to, on_error=_note, **kit)
