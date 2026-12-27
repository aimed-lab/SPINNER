"""Vercel serverless entry point for SPINNER's scoring API.

Open and free to everyone. How many requests one visitor may make in an hour, a
day, a week and a month is SDD Console's rule, the same on every SDD site: read
from there every hour (src/spinner/sdd_network.py), never set here. Past it the
answer is HTTP 429 with a Retry-After header. An admin can pause SPINNER in SDD
Console: then it answers HTTP 503. Requests that carry a valid developer API key
(lab members and smartdrugdiscovery.org partners) bypass the limit.

Developer keys live in the SPINNER_API_KEYS environment variable, comma
separated, and in any extra variable whose name starts with SPINNER_API_KEYS_
(e.g. SPINNER_API_KEYS_SDD_TARGETS for one partner, so that partner can be added
or revoked without retyping the shared list). Each entry is one of:

    key
    key:label
    key:label:YYYY-MM-DD      <- optional expiry date (enforced)

The label is for your own records (e.g. who holds the key). If a key has an
expiry date and today is past it, the key is rejected with HTTP 401 ("key
expired") — the holder falls back to the open, rate-limited tier by dropping the
header, or requests a renewed key. A malformed date is ignored (the key keeps
working) so a typo can never lock everyone out.

Configuration (Vercel environment variables, all optional):
  SPINNER_API_KEYS          Developer keys (see format above).
  SPINNER_API_KEYS_<NAME>   More developer keys, same format, one variable per
                            partner (optional).
  UPSTASH_REDIS_REST_URL    Upstash Redis REST URL: visitors are counted there,
  UPSTASH_REDIS_REST_TOKEN  together for every copy of this function.
  SDD_CONSOLE_CLIENT_ID     SPINNER's service client (spinner-service) in SDD
  SDD_CONSOLE_CLIENT_SECRET sign-in, to read its own part of the network policy.

Without the Upstash variables, or when the store fails, each running copy of
this function counts by itself: a looser count, but never none.
"""

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
import datetime
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.request

# The scoring code lives in the repo's src/ package; make it importable.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from spinner.sdd_network import SddNetwork  # noqa: E402
from spinner.webapp import analyze_edges_text  # noqa: E402

NETWORK = SddNetwork("spinner")

WINDOW_PHRASE = {"hour": "this hour", "day": "today", "week": "this week", "month": "this month"}


def _windows(now: datetime.datetime) -> dict:
    """The UTC window of each kind `now` is in, as (its first day or hour, seconds until it ends)."""
    hour = now.replace(minute=0, second=0, microsecond=0)
    day = hour.replace(hour=0)
    monday = day - datetime.timedelta(days=day.weekday())
    first = day.replace(day=1)
    ends = {
        "hour": (hour, hour + datetime.timedelta(hours=1)),
        "day": (day, day + datetime.timedelta(days=1)),
        "week": (monday, monday + datetime.timedelta(days=7)),
        "month": (first, (first + datetime.timedelta(days=32)).replace(day=1)),
    }
    return {w: (f"{start:%Y%m%d%H}", max(1, int((end - now).total_seconds()))) for w, (start, end) in ends.items()}


def _key_registry() -> dict:
    """Map developer api_key -> expiry (datetime.date) or None (never expires).

    Reads SPINNER_API_KEYS plus every SPINNER_API_KEYS_<NAME> variable, in name
    order, so a partner key can live in its own variable.
    """
    names = ["SPINNER_API_KEYS"] + sorted(
        n for n in os.environ if n.startswith("SPINNER_API_KEYS_")
    )
    raw = ",".join(os.environ.get(n, "") for n in names)
    reg = {}
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        fields = part.split(":")
        key = fields[0].strip()
        if not key:
            continue
        expiry = None
        if len(fields) >= 3 and fields[2].strip():
            try:
                expiry = datetime.date.fromisoformat(fields[2].strip())
            except ValueError:
                expiry = None  # malformed date -> ignore (never lock out)
        reg[key] = expiry
    return reg


def _request_key(headers) -> str:
    key = headers.get("X-API-Key", "").strip()
    if not key:
        auth = headers.get("Authorization", "").strip()
        if auth.lower().startswith("bearer "):
            key = auth[7:].strip()
    return key


def _key_status(headers):
    """Classify the request's developer key.

    Returns (status, expiry) where status is:
      "valid"   present, recognised, not expired -> bypass the rate limit
      "expired" present, recognised, past its expiry date -> reject (401)
      "absent"  no key, or an unrecognised key -> anonymous, rate limited
    """
    key = _request_key(headers)
    if not key:
        return "absent", None
    matched = None
    for known, expiry in _key_registry().items():
        if hmac.compare_digest(key, known):
            matched = expiry
            break
    else:
        return "absent", None  # unknown key -> treat as anonymous
    if matched is not None and datetime.date.today() > matched:
        return "expired", matched
    return "valid", matched


def _client_ip(headers) -> str:
    fwd = headers.get("X-Forwarded-For", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return headers.get("X-Real-IP", "") or "unknown"


# Counts one request in every window at once, unless one of them is full (then it counts nowhere).
# KEYS: one per window. ARGV: each window's cap, then each window's seconds left.
# Returns {1, the counts} or {0, which window is full}.
_LUA = (
    "for i=1,#KEYS do "
    "if tonumber(redis.call('GET',KEYS[i]) or '0')>=tonumber(ARGV[i]) then return {0,i} end end "
    "local r={1} "
    "for i=1,#KEYS do local c=redis.call('INCR',KEYS[i]) "
    "if c==1 then redis.call('EXPIRE',KEYS[i],ARGV[#KEYS+i]) end r[i+1]=c end "
    "return r"
)

# This copy's own count, for when there is no store: key -> [count, when its window ends].
_HERE: dict = {}


def _count_here(keys: list, caps: list, ends_in: list) -> list:
    now = time.time()
    if len(_HERE) > 20_000:
        for k in [k for k, (_, end) in _HERE.items() if end <= now]:
            del _HERE[k]
    for i, key in enumerate(keys):
        if _HERE.get(key, (0, 0))[0] >= caps[i]:
            return [0, i + 1]
    for key, left in zip(keys, ends_in):
        _HERE.setdefault(key, [0, now + left])[0] += 1
    return [1] + [_HERE[k][0] for k in keys]


def _count_in_store(keys: list, caps: list, ends_in: list):
    """The same in Redis, or None when there is no store or it doesn't answer."""
    # Vercel's Upstash/KV integration injects KV_REST_API_* (the same Upstash REST
    # endpoint + token); accept either naming so it works out of the box.
    url = (os.environ.get("UPSTASH_REDIS_REST_URL") or os.environ.get("KV_REST_API_URL") or "").rstrip("/")
    token = os.environ.get("UPSTASH_REDIS_REST_TOKEN") or os.environ.get("KV_REST_API_TOKEN") or ""
    if not url or not token:
        return None
    req = urllib.request.Request(
        url,
        data=json.dumps(["EVAL", _LUA, str(len(keys)), *keys, *map(str, caps), *map(str, ends_in)]).encode("utf-8"),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            res = [int(n) for n in json.loads(resp.read().decode("utf-8"))["result"]]
        return res if len(res) == (len(keys) + 1 if res[0] else 2) else None
    except Exception:
        return None


def _visitor(ip: str) -> str:
    """The address itself is never stored, only this."""
    secret = os.environ.get("UPSTASH_REDIS_REST_TOKEN") or os.environ.get("KV_REST_API_TOKEN") or "spinner"
    return hmac.new(secret.encode(), ip.encode(), hashlib.sha256).hexdigest()[:32]


def _check_rate(ip: str, caps: dict):
    """Count one request. Returns (allowed, window, its cap, left in it, seconds until it starts
    again): the hour when it is allowed, else the window that is full."""
    windows = _windows(datetime.datetime.now(datetime.timezone.utc))
    names = list(windows)
    keys = [f"rl:{_visitor(ip)}:{w}:{windows[w][0]}" for w in names]
    limits = [caps[w] for w in names]
    ends_in = [windows[w][1] for w in names]
    res = _count_in_store(keys, limits, ends_in) or _count_here(keys, limits, ends_in)
    if not res[0]:
        i = res[1] - 1
        return False, names[i], limits[i], 0, ends_in[i]
    return True, "hour", limits[0], max(0, limits[0] - res[1]), ends_in[0]


class handler(BaseHTTPRequestHandler):
    server_version = "SpinnerVercel/0.3"

    def log_message(self, format, *args):  # noqa: A002
        return

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-API-Key")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")

    def _send_json(self, status, payload, extra_headers=None):
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self._cors()
        for name, value in (extra_headers or {}).items():
            self.send_header(name, str(value))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(int(HTTPStatus.NO_CONTENT))
        self._cors()
        self.end_headers()

    def do_POST(self):
        if NETWORK.paused():
            self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "SPINNER is paused right now."})
            return
        status, expiry = _key_status(self.headers)
        headers = {}
        if status == "valid":
            headers["X-RateLimit-Bypass"] = "api-key"
        elif status == "expired":
            self._send_json(
                HTTPStatus.UNAUTHORIZED,
                {
                    "error": (
                        f"Developer API key expired on {expiry.isoformat()}. Request a "
                        "renewed key (lab members / smartdrugdiscovery.org partners), or "
                        "drop the key header to use the free rate-limited tier."
                    )
                },
                {"X-API-Key-Status": f"expired:{expiry.isoformat()}"},
            )
            return
        else:  # absent / unknown key -> anonymous, rate limited
            allowed, window, limit, remaining, reset_s = _check_rate(_client_ip(self.headers), NETWORK.caps())
            headers = {
                "X-RateLimit-Limit": limit,
                "X-RateLimit-Remaining": remaining,
                "X-RateLimit-Reset": reset_s,
            }
            if not allowed:
                headers["Retry-After"] = reset_s
                self._send_json(
                    HTTPStatus.TOO_MANY_REQUESTS,
                    {
                        "error": (
                            f"Too many requests {WINDOW_PHRASE[window]} ({limit:,}). Try again in "
                            f"{reset_s} seconds, or use a developer API key (lab members and "
                            "smartdrugdiscovery.org partners)."
                        )
                    },
                    headers,
                )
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
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, headers)
            return
        self._send_json(HTTPStatus.OK, result, headers)
