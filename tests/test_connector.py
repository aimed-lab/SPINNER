"""SPINNER in the SDD connector: src/spinner/connector.py and api/connector.py. SDD Console is played by a key made here."""

import base64
import http.client
import importlib.util
import itertools
import json
import math
import os
import pathlib
import random
import subprocess
import sys
import threading
import time
from http.server import HTTPServer
from urllib.parse import unquote

import pytest

HERE = os.path.dirname(__file__)
SRC = os.path.join(HERE, "..", "src")
sys.path.insert(0, SRC)

ed25519 = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat  # noqa: E402

from spinner import connector as c  # noqa: E402

CONSOLE = "https://console.test"
SUB = "11111111-2222-3333-4444-555555555555"
KEY = ed25519.Ed25519PrivateKey.generate()
EDGES = "TP53,MDM2,0.999\nTP53,EP300,0.99\nMDM2,MDM4,0.98\nTP53,MDM4,0.97\nEP300,CREBBP,0.96\nCREBBP,TP53,0.95\nCHEK2,TP53,0.91\nCHEK2,BRCA1,0.8\nBRCA1,BARD1,0.99\nBRCA1,RAD51,0.85\nRAD51,BRCA2,0.97"


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def statement(key=KEY, **claims):
    now = int(time.time())
    head = {"alg": "EdDSA", "typ": "sdd-member+jwt", "kid": "k1"}
    body = {"iss": CONSOLE, "aud": c.ADDRESS, "sub": SUB, "scope": "read", "iat": now, "exp": now + 120, **claims}
    signed = ".".join(b64(json.dumps(p).encode()) for p in (head, body))
    return f"Bearer {signed}.{b64(key.sign(signed.encode()))}"


def keys(_url):
    x = b64(KEY.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))
    return json.dumps({"keys": [{"kty": "OKP", "crv": "Ed25519", "x": x, "kid": "k1"}]}).encode()


class Network:
    def __init__(self, open_to=True):
        self.said, self.asked = open_to, []

    def open_to(self, sub):
        self.asked.append(sub)
        return self.said


def ask(method, params=None, *, auth="", network=None):
    raw = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}).encode()
    status, _, body = c.answer("POST", statement() if auth == "" else auth, lambda most: raw[:most], network=network or Network(), console_url=CONSOLE, fetch=keys)
    return status, json.loads(body)


def call(tool, **args):
    status, body = ask("tools/call", {"name": tool, "arguments": args})
    assert status == 200, body
    text = body["result"]["content"][0]["text"]
    return text if body["result"].get("isError") else json.loads(text)


# ── who is let in ───────────────────────────────────────────────────────────


def test_a_member_gets_the_list_and_every_tool_only_reads():
    network = Network()
    status, body = ask("tools/list", network=network)
    assert status == 200 and network.asked == [SUB]
    assert [t["name"] for t in body["result"]["tools"]] == ["score_network", "find_route", "read_guide"]
    assert all(t["annotations"]["readOnlyHint"] is True for t in body["result"]["tools"])


def test_nobody_else():
    network = Network()
    other = ed25519.Ed25519PrivateKey.generate()
    for auth in (None, "Bearer a.b.c", statement(other), statement(aud="https://spinner.smartdrugdiscovery.org/api/analyze"), statement(iss="https://elsewhere.test"), statement(exp=1)):
        assert ask("tools/list", auth=auth, network=network)[0] == 401
    assert network.asked == []  # nobody is asked about before the statement is good
    status, body = ask("tools/list", network=Network(False))
    assert status == 403 and body["error"]["data"]["reason"] == "not_a_member"
    assert ask("tools/list", network=Network(None))[0] == 503


def test_an_old_answer_about_someone_lets_nobody_in():
    w = {"up": True, "open": True, "t": 1_798_000_000.0, "asked": 0}

    def fetch(_method, url, _headers, _body):
        if not w["up"]:
            raise ConnectionRefusedError()
        if url.endswith("/token"):
            return 200, {"access_token": "t", "expires_in": 300}
        w["asked"] += 1
        return 200, {"this_app": w["open"]}

    m = c.Members("spinner", client=lambda: ("spinner-service", "s"), fetch=fetch, now=lambda: w["t"], log=lambda _m: None)
    assert m.open_to(SUB) is True and m.open_to(SUB) is True and w["asked"] == 1
    w["up"] = False
    w["t"] += 14 * 60
    assert m.open_to(SUB) is True  # 14 minutes old
    w["t"] += 2 * 60
    assert m.open_to(SUB) is None  # 16 minutes old: can't tell
    w.update(up=True, open=False)
    w["t"] += 60
    assert m.open_to(SUB) is False
    w["open"] = True
    w["t"] += 5 * 60
    assert m.open_to(SUB) is True
    assert c.Members("spinner", client=lambda: None, log=lambda _m: None).open_to(SUB) is None


def test_the_list_comes_without_loading_the_engines():
    code = "import sys; sys.path.insert(0, sys.argv[1]); import spinner.connector; print([m for m in ('numpy', 'pandas', 'scipy', 'wiper', 'winner') if m in sys.modules])"
    assert subprocess.run([sys.executable, "-c", code, SRC], capture_output=True, text=True, check=True).stdout.strip() == "[]"


# ── over HTTP, as on Vercel ─────────────────────────────────────────────────


@pytest.fixture
def site(monkeypatch):
    for name in ("SDD_CONSOLE_CLIENT_ID", "SDD_CONSOLE_CLIENT_SECRET"):
        monkeypatch.delenv(name, raising=False)
    spec = importlib.util.spec_from_file_location("api_connector", os.path.join(HERE, "..", "api", "connector.py"))
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    real = api.answer
    monkeypatch.setattr(api, "answer", lambda *a, **k: real(*a, console_url=CONSOLE, fetch=keys, **k))
    api.NETWORK = type("Open", (Network,), {"paused": lambda self: self.stop})()
    api.NETWORK.stop = False
    server = HTTPServer(("127.0.0.1", 0), api.handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def send(method="POST", body=b"", **headers):
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=20)
        conn.request(method, "/api/connector", body, {k.replace("_", "-"): v for k, v in headers.items()})
        r = conn.getresponse()
        raw = r.read()
        return r.status, json.loads(raw) if raw else None

    yield api, send
    server.shutdown()
    server.server_close()


def test_over_http(site):
    api, send = site
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode()
    status, answer = send(body=body, Authorization=statement())
    assert status == 200 and len(answer["result"]["tools"]) == 3
    assert send(body=body)[0] == 401
    assert send("GET")[0] == 405
    assert send("HEAD") == (405, None)
    assert send(body=b"x" * 300_000, Authorization=statement())[0] == 413
    api.NETWORK.stop = True
    status, answer = send(body=body, Authorization=statement())
    assert status == 503 and "paused" in answer["error"]["message"]


# ── what the tools say ──────────────────────────────────────────────────────


def test_the_scores_are_the_pages_own():
    from spinner.webapp import analyze_edges_text

    page, got = analyze_edges_text(EDGES), call("score_network", edges=EDGES, top=100)
    by_edge = {(e["source"], e["target"]): e for e in page["edges"]}
    assert got["nodes"] == page["summary"]["nodeCount"] and got["edges"] == len(got["top_edges"]) == 11
    for row in got["top_edges"]:
        e = by_edge[tuple(row["edge"])]
        assert (row["weight"], row["weight_rank"], row["wiper1_rank"], row["wiper2_rank"]) == (e["rawWeight"], e["rawRank"], e["wiper1"]["rank"], e["wiper2"]["rank"])
        assert math.isclose(row["wiper2_score"], e["wiper2"]["score"], rel_tol=1e-3, abs_tol=1e-12)
    ranks = [r["wiper2_rank"] for r in got["top_edges"]]
    assert ranks == sorted(ranks)
    assert {n["node"]: n["winner_rank"] for n in got["top_nodes"]} == {n["id"]: n["rank"] for n in page["nodes"]}
    # The only way from TP53's side to BRCA1's has the lowest weight, and much runs through it.
    first = got["higher_than_their_weight"][0]
    assert first["edge"] == ["BRCA1", "CHEK2"] and first["weight_rank"] == 11 and first["wiper2_rank"] <= 2
    assert all(r["wiper2_rank"] > r["weight_rank"] for r in got["lower_than_their_weight"])


def test_the_choices_of_score_network():
    got = call("score_network", edges=EDGES, top=2, rank_by="weight", nodes=["brca1", "BRCA1"], suggest_edges=True)
    assert [r["weight_rank"] for r in got["top_edges"]] == [1, 2] and "higher_than_their_weight" not in got
    assert [n["node"] for n in got["asked_about"]] == ["BRCA1"] and len(got["asked_about"][0]["its_edges"]) == 3
    given = {frozenset(line.split(",")[:2]) for line in EDGES.splitlines()}
    assert got["suggested_edges"] and not any(frozenset(s["edge"]) in given for s in got["suggested_edges"])
    assert "NOPE isn't in this network" in call("score_network", edges=EDGES, nodes=["NOPE"])


def test_an_engine_that_fails_is_not_stood_in_for(monkeypatch):
    from spinner import webapp

    def no(*_a, **_k):
        raise MemoryError()

    monkeypatch.setattr(webapp, "run_wiper2", no)
    got = call("score_network", edges=EDGES, top=3)
    assert got["edges_ranked_by"] == "weight" and "wiper2_rank" not in got["top_edges"][0]
    assert "WIPER2 not computed" in got["warnings"][0]
    monkeypatch.setattr(webapp, "run_winner", no)
    got = call("score_network", edges=EDGES, nodes=["BRCA1"])
    assert got["top_nodes"] == [] and got["asked_about"][0]["node"] == "BRCA1"


def test_a_network_that_cannot_be_read_is_told_why():
    assert "line 2: weight 0" in call("score_network", edges="A B 0.5\nB C 0\n")
    assert "up to 2,000" in call("score_network", edges="\n".join(f"N{i},N{i + 1},0.5" for i in range(2001)))
    assert "up to 2,000" in call("find_route", edges="\n" * 7000 + "A B 0.5", from_node="A", to_node="B")
    assert call("find_route", edges="node1,node2,weight\nA,B,0.5", from_node="A", to_node="B")["warnings"][0].startswith("Line 1 was read as a column header")


def test_the_link_opens_the_same_network():
    link = call("score_network", edges=EDGES, suggest_edges=True)["link"]
    data = unquote(link.split("#data=")[1])
    assert json.loads(base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))) == {"text": EDGES, "includeNovel": True}
    long = call("find_route", edges="\n".join(f"NODE{i},NODE{i + 1},0.5" for i in range(100)), from_node="NODE0", to_node="NODE9")
    assert long["link"] == c.SITE and "too long" in long["link_note"] and long["steps"] == 9


@pytest.mark.parametrize("by", ["weight", "steps"])
def test_a_route_is_the_best_of_all(by):
    rnd = random.Random(7)
    for _ in range(25):
        nodes = [f"n{i}" for i in range(6)]
        w = {frozenset(p): round(rnd.uniform(0.05, 0.98), 3) for p in itertools.combinations(nodes, 2) if rnd.random() < 0.45}
        if not w:
            continue
        here = sorted({n for p in w for n in p})
        a, b = here[0], here[-1]
        between = [n for n in here if n not in (a, b)]
        paths = [(a, *mid, b) for k in range(len(between) + 1) for mid in itertools.permutations(between, k)]
        chances = [(math.prod(w[frozenset(s)] for s in zip(p, p[1:])), len(p) - 1) for p in paths if all(frozenset(s) in w for s in zip(p, p[1:]))]
        got = call("find_route", edges="\n".join(f"{min(p)} {max(p)} {x}" for p, x in w.items()), from_node=a, to_node=b, by=by)
        assert got["found"] is bool(chances)
        if not chances:
            continue
        if by == "steps":
            assert got["steps"] == min(n for _, n in chances)
        else:
            assert math.isclose(got["probability_all_hold"], max(x for x, _ in chances), rel_tol=1e-3)


def test_the_guides_are_the_repositorys():
    for name in c.GUIDES:
        first = call("read_guide", guide=name)
        text = "".join([first["text"], *(call("read_guide", guide=name, part=i)["text"] for i in range(2, first["parts"] + 1))])
        assert text == (c.DOCS / c.GUIDES[name]).read_text(encoding="utf-8")
    assert "This guide has 1 part." in call("read_guide", guide="methods", part=9)


def test_a_fault_is_noted_without_what_was_asked(monkeypatch, capsys):
    monkeypatch.setitem(c.GUIDES, "methods", "GONE-SECRETNAME.md")
    status, body = ask("tools/call", {"name": "read_guide", "arguments": {"guide": "methods"}})
    assert status == 500 and "SECRETNAME" not in json.dumps(body)
    err = capsys.readouterr().err
    assert "read_guide failed (FileNotFoundError)" in err and "SECRETNAME" not in err


def test_vercel_installs_what_the_address_needs():
    # Vercel reads pyproject.toml. A package named only in requirements.txt is missing there, and the
    # address can't start.
    tomllib = pytest.importorskip("tomllib")
    root = pathlib.Path(__file__).resolve().parents[1]
    installed = tomllib.loads((root / "pyproject.toml").read_text())["project"]["dependencies"]
    listed = [line.strip() for line in (root / "requirements.txt").read_text().splitlines()]
    assert sorted(installed) == sorted(line for line in listed if line and not line.startswith("#"))
    assert any(line.startswith("cryptography") for line in installed)
