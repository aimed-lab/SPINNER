"""SDD Console's policy and visitor limits: src/spinner/sdd_network.py and api/analyze.py."""

import datetime
import importlib.util
import json
import os
import sys
import types
from urllib.parse import parse_qs, urlparse

import pytest

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from spinner.sdd_network import CAPS_UNTIL_CONSOLE_SAYS, SddNetwork  # noqa: E402

LIMITS = {"free_per_hour": 5, "free_per_day": 6, "free_per_week": 7, "free_per_month": 8}


class Console:
    """SDD sign-in and SDD Console, as this app sees them."""

    def __init__(self):
        self.up = True
        self.state = "open"
        self.open_to = {"kc-1": True}
        self.limits = dict(LIMITS)
        self.calls = []
        self.t = 1_798_000_000.0

    def fetch(self, method, url, headers, body):
        u = urlparse(url)
        self.calls.append(u.path)
        if not self.up:
            raise ConnectionRefusedError()
        if u.path.endswith("/token"):
            form = parse_qs(body.decode())
            return (200, {"access_token": "t", "expires_in": 300}) if form["client_secret"] == ["s"] else (401, {})
        if u.path == "/api/v1/limits":
            assert "Authorization" not in headers
            return 200, self.limits
        if headers.get("Authorization") != "Bearer t":
            return 401, {}
        if u.path == "/api/v1/policy":
            return 200, {"version": "v", "app": {"slug": "spinner", "state": self.state}, "refresh_after_s": 3600}
        if u.path == "/api/v1/ladder":
            return 200, {"this_app": self.open_to.get(parse_qs(u.query)["account"][0], False)}
        return 404, {}

    def network(self, client=("spinner-service", "s")):
        return SddNetwork("spinner", client=lambda: client, fetch=self.fetch, now=lambda: self.t, log=lambda m: None)


def test_the_caps_are_the_consoles_and_a_change_reaches_the_app_within_the_hour():
    c = Console()
    net = c.network(client=None)
    assert net.caps() == {"hour": 5, "day": 6, "week": 7, "month": 8}
    c.limits["free_per_hour"] = 50
    assert net.caps()["hour"] == 5
    c.t += 3601
    assert net.caps()["hour"] == 50


def test_the_last_caps_stand_while_the_console_is_away():
    c = Console()
    net = c.network()
    c.up = False
    assert net.caps() == CAPS_UNTIL_CONSOLE_SAYS
    c.up = True
    assert net.caps() == CAPS_UNTIL_CONSOLE_SAYS, "asked again after a minute, not on every request"
    c.t += 61
    assert net.caps()["hour"] == 5
    c.up = False
    c.t += 7200
    assert net.caps()["hour"] == 5
    c.up, c.limits = True, {"free_per_hour": None}
    c.t += 61
    assert net.caps()["hour"] == 5, "an answer that isn't one says nothing"


def test_paused_follows_the_console_and_stays_while_it_is_away():
    c = Console()
    net = c.network()
    assert net.paused() is False
    c.state = "paused"
    c.t += 3601
    assert net.paused() is True
    c.up = False
    c.t += 3601
    assert net.paused() is True
    c.up, c.state = True, "open"
    c.t += 61
    assert net.paused() is False


def test_without_its_client_the_app_is_not_paused_and_asks_nothing():
    c = Console()
    net = c.network(client=None)
    assert net.paused() is False and net.configured is False
    assert net.open_to("kc-1") is None
    assert c.calls == []


def test_who_the_app_is_open_to():
    c = Console()
    net = c.network()
    assert net.open_to("kc-1") is True and net.open_to("kc-2") is False
    c.open_to["kc-1"] = False
    assert net.open_to("kc-1") is True, "an answer stands for five minutes"
    c.t += 301
    assert net.open_to("kc-1") is False
    c.up = False
    c.t += 3600
    assert net.open_to("kc-1") is False, "the last answer stands"
    assert net.open_to("kc-3") is None, "never answered: unknown, not yes"


# ── api/analyze.py ──────────────────────────────────────────────────────────


@pytest.fixture
def analyze(monkeypatch):
    stub = types.ModuleType("spinner.webapp")
    stub.analyze_edges_text = lambda *a, **k: {"ok": True}
    monkeypatch.setitem(sys.modules, "spinner.webapp", stub)
    for name in list(os.environ):
        if name.startswith(("SPINNER_", "UPSTASH_", "KV_REST_", "SDD_")):
            monkeypatch.delenv(name)
    spec = importlib.util.spec_from_file_location("spinner_api_analyze_limits", os.path.join(HERE, "..", "api", "analyze.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.console = Console()
    mod.NETWORK = mod.console.network()
    return mod


def post(mod, ip="203.0.113.7", **headers):
    """One POST through the real handler: (status, headers, body)."""
    import io

    body = json.dumps({"text": "A\tB\t0.9"}).encode()
    h = mod.handler.__new__(mod.handler)
    h.headers = {"Content-Length": str(len(body)), "X-Forwarded-For": ip, **headers}
    h.rfile, h.wfile = io.BytesIO(body), io.BytesIO()
    sent = {}
    h.send_response = lambda status: sent.update(status=status)
    h.send_header = lambda k, v: sent.update({k: v})
    h.end_headers = lambda: None
    h.do_POST()
    return sent["status"], sent, json.loads(h.wfile.getvalue())


def test_without_a_store_visitors_are_still_counted(analyze):
    for left in (4, 3, 2, 1, 0):
        status, headers, _ = post(analyze)
        assert (status, headers["X-RateLimit-Remaining"]) == (200, "%d" % left)
    status, headers, body = post(analyze)
    assert status == 429 and 0 < int(headers["Retry-After"]) <= 3600
    assert body["error"].startswith("Too many requests this hour (5).")
    assert post(analyze, ip="203.0.113.8")[0] == 200


def test_the_longer_windows_hold_too(analyze):
    analyze.console.limits = {**LIMITS, "free_per_hour": 100, "free_per_day": 2}
    assert [post(analyze)[0] for _ in range(3)] == [200, 200, 429]
    assert "today (2)" in post(analyze)[2]["error"]


def test_a_paused_app_answers_no_one(analyze, monkeypatch):
    monkeypatch.setenv("SPINNER_API_KEYS", "spnr_a:owner")
    assert post(analyze, **{"X-API-Key": "spnr_a"})[0] == 200
    analyze.console.state = "paused"
    analyze.console.t += 3601
    assert post(analyze, **{"X-API-Key": "spnr_a"})[0] == 503


def test_windows_are_utc_calendar_windows(analyze):
    w = analyze._windows(datetime.datetime(2026, 12, 31, 23, 30, tzinfo=datetime.timezone.utc))  # a Thursday
    assert w["hour"] == ("2026123123", 1800)
    assert w["day"] == ("2026123100", 1800)
    assert w["week"] == ("2026122800", 1800 + 3 * 86400)
    assert w["month"] == ("2026120100", 1800)


def test_the_store_is_asked_once_with_every_window_and_no_address(analyze, monkeypatch):
    seen = []

    class Answer:
        def __init__(self, result):
            self.result = result

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"result": self.result}).encode()

    monkeypatch.setenv("KV_REST_API_URL", "https://store")
    monkeypatch.setenv("KV_REST_API_TOKEN", "x")
    monkeypatch.setattr(analyze.urllib.request, "urlopen", lambda req, timeout: seen.append(json.loads(req.data)) or Answer(answers.pop(0)))
    answers = [[1, 2, 2, 2, 2], [0, 3], []]
    status, headers, _ = post(analyze)
    assert status == 200 and headers["X-RateLimit-Remaining"] == "3"
    cmd = seen[0]
    assert cmd[2] == "4" and cmd[7:11] == ["5", "6", "7", "8"] and "203.0.113.7" not in json.dumps(cmd)
    assert "this week (7)" in post(analyze)[2]["error"]
    assert post(analyze)[0] == 200, "an answer that isn't one: counted here"
    assert analyze._HERE
