"""An app's address in the one SDD connector, for an app in Python (aimed-lab/sdd-console,
docs/ai-connector.md, decisions D-100, D-101 and D-132).

An MCP server that only SDD Console can call, and that only reads: sdd-connector.js and
sdd-signed-call.js in one file, with the same answers. Copy it into the app as it is: a fix is made in
the console's docs/kit first. It needs Python 3.9 or later and the package `cryptography`, and holds
nothing secret. Server only.

    connector = make_connector(name="sdd-orbit", title="SDD Orbit", version="1.0.0", instructions="...", tools=[{
        "name": "search_runs", "title": "Search runs", "description": "...",
        "inputSchema": {"type": "object", "properties": {"query": {"type": "string", "maxLength": 200}}, "required": ["query"]},
        "run": lambda args, ctx: {"runs": search(args["query"])},
    }])

    # POST https://orbit.smartdrugdiscovery.org/api/connector
    status, headers, body = connector(method, authorization, read_body, address=ADDRESS, member=is_member)

ADDRESS is a constant of the app, written exactly as in the console (Admin > AI tools). Never build it
from the request: a statement made for any other app would then do.

`read_body` is a function that gives the request's body (bytes). It is called only once the call is let
in, and given how many bytes are wanted at most. With http.server, never ask for more than was sent, or the
read waits for the rest: lambda most: self.rfile.read(min(most, int(self.headers.get("content-length") or 0))).

`member` is for an app by invitation (`member` in the console). It is asked on every request, tools/list
included, whether the SDD account is one of the app's members, and answers True, False, or None when that
can't be told just now. Anything but True lets nobody in. An app that is open to everyone passes
member=EVERYONE: then every account the console lets in gets the same answers.

A tool's `run` gets the input and {"sub": the SDD account asking}, or what `ctx(sub)` makes of it when that
is given. A number that isn't one (NaN, Infinity) is answered as null, as JavaScript does.

A tool may only read. One that has something to say to the person ("No run has that id.") raises Say. Any
other error is answered with one general sentence and given to `on_error`, with the tool's name and never
what was asked.
"""
import base64
import json
import math
import re
import threading
import time
import urllib.request

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26")
MAX_BODY = 64 * 1024
CONSOLE = "https://console.smartdrugdiscovery.org"
TYPE = "sdd-member+jwt"
# Seconds of clock difference allowed either way.
SKEW_S = 30
# No statement is older than this, whatever it says itself.
MAX_AGE_S = 5 * 60
KEYS_MAX_AGE_S = 10 * 60
# A key not seen before makes the keys be read again, at most this often.
KEYS_GAP_S = 30
# After the keys couldn't be read they are left alone this long: anyone can send a statement that needs them.
KEYS_RETRY_S = 5
KEYS_TIMEOUT_S = 5
KEYS_MAX_BYTES = 64 * 1024

# For an app that is open to everyone, in place of `member`. Written out, so that it is never left out by mistake.
EVERYONE = object()


class Say(Exception):
    """Something to tell the person who asked: shown to them as it is."""


# ---------------------------------------------------------------------------
# Did SDD Console sign this call for this address?
# ---------------------------------------------------------------------------

_BEARER = re.compile(r"Bearer ([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)", re.IGNORECASE)


def _bytes(part):
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def _no_constant(_name):
    raise ValueError("not JSON")


def _json(raw):
    # NaN and Infinity are Python's, not JSON's.
    return json.loads(raw, parse_constant=_no_constant)


def _number(v):
    # A whole number in Python has no largest value, and isfinite can't take one that is beyond a float.
    return (isinstance(v, int) and not isinstance(v, bool)) or (isinstance(v, float) and math.isfinite(v))


def _nulls(v):
    """The same value with null for every number that isn't one."""
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, dict):
        return {k: _nulls(x) for k, x in v.items()}
    return [_nulls(x) for x in v] if isinstance(v, (list, tuple)) else v


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _fetch(url):
    request = urllib.request.Request(url, headers={"accept": "application/json", "user-agent": "SDD-Connector-App/1.0"})
    with urllib.request.build_opener(_NoRedirect).open(request, timeout=KEYS_TIMEOUT_S) as answer:
        return answer.read(KEYS_MAX_BYTES)


def _read_keys(console_url, fetch):
    """The console's public keys, by id. Raises when they can't be read."""
    body = _json(fetch(console_url + "/.well-known/sdd-connector-keys.json"))
    keys = {}
    for k in (body.get("keys") if isinstance(body, dict) else None) or []:
        if not isinstance(k, dict) or k.get("kty") != "OKP" or k.get("crv") != "Ed25519":
            continue
        if isinstance(k.get("x"), str) and isinstance(k.get("kid"), str):
            keys[k["kid"]] = Ed25519PublicKey.from_public_bytes(_bytes(k["x"]))
    # An answer without a key is no answer: it mustn't replace the keys that are held.
    if not keys:
        raise RuntimeError("SDD Console's keys held none that can be used")
    return keys


_held = {}
_reading = threading.Lock()
_NEVER = -math.inf


def _within(now, then, seconds):
    # Close to it either way, so a clock that is set back doesn't hold anything up.
    return abs(now - then) <= seconds


def _key_for(console_url, kid, fetch, now):
    # A key that is held needs no waiting: one call with an unknown key id mustn't hold up the others.
    held = _held.get(console_url)
    if held and _within(now, held["read"], KEYS_MAX_AGE_S):
        key = held["keys"].get(kid)
        if key is not None:
            return key
    # One at a time: calls that come together wait for one read of the keys, and share what it found or that it failed.
    began = time.monotonic()
    with _reading:
        return _find_key(console_url, kid, fetch, now + (time.monotonic() - began))


def _find_key(console_url, kid, fetch, now):
    held = _held.setdefault(console_url, {"keys": {}, "read": _NEVER, "asked": _NEVER, "failed": _NEVER})
    fresh = _within(now, held["read"], KEYS_MAX_AGE_S)
    if fresh and (kid in held["keys"] or _within(now, held["asked"], KEYS_GAP_S)):
        return held["keys"].get(kid)
    if _within(now, held["failed"], KEYS_RETRY_S):
        raise RuntimeError("SDD Console's keys couldn't be read a moment ago")
    if fresh:
        held["asked"] = now
    began = time.monotonic()
    try:
        keys = _read_keys(console_url, fetch)
    except Exception:
        # When it failed, not when it began: a console that hangs takes a while to fail.
        held["failed"] = now + (time.monotonic() - began)
        raise
    held.update(keys=keys, read=now, asked=now, failed=_NEVER)
    return keys.get(kid)


def signed_call(authorization, *, address, console_url=CONSOLE, fetch=_fetch, now=None):
    """The SDD account (Keycloak sub) SDD Console says is asking, or None when the statement is missing or isn't good.

    Raises when the console's keys can't be read: answer 503 then, never let the call in.
    """
    if not address:
        raise ValueError("Give this app's own address, as it is in SDD Console.")
    now = time.time() if now is None else now
    m = _BEARER.fullmatch(str(authorization or "").strip())
    if not m or len(m.group(0)) > 2100:
        return None
    head, payload, signature = m.groups()
    try:
        header, claims, signature = _json(_bytes(head)), _json(_bytes(payload)), _bytes(signature)
    except (ValueError, RecursionError):
        return None
    if not isinstance(header, dict) or not isinstance(claims, dict):
        return None
    if header.get("alg") != "EdDSA" or header.get("typ") != TYPE or "crit" in header or not isinstance(header.get("kid"), str):
        return None
    # Everything that can be seen without the key first, so a statement for another app costs nothing.
    issuer = console_url.rstrip("/")
    if claims.get("iss") != issuer or claims.get("aud") != address:
        return None
    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub or claims.get("scope") != "read":
        return None
    exp, iat = claims.get("exp"), claims.get("iat")
    if not _number(exp) or exp <= now - SKEW_S:
        return None
    if not _number(iat) or iat > now + SKEW_S or iat < now - MAX_AGE_S - SKEW_S:
        return None
    if "nbf" in claims and not (_number(claims["nbf"]) and claims["nbf"] <= now + SKEW_S):
        return None
    key = _key_for(issuer, header["kid"], fetch, now)
    if key is None:
        return None
    try:
        key.verify(signature, f"{head}.{payload}".encode("ascii"))
    except InvalidSignature:
        return None
    return sub


# ---------------------------------------------------------------------------
# The MCP server
# ---------------------------------------------------------------------------

def problem_with(schema, value, at=""):
    """What is wrong with a value, by the part of JSON Schema the tools use; the first thing found, or None."""
    it = at or "The input"
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(value, dict):
            return f"{it} must be an object."
        known = schema.get("properties", {})
        for k in schema.get("required", []):
            if k not in value:
                return f"{at + '.' if at else ''}{k} is needed."
        for k, v in value.items():
            if k not in known:
                return f"There is no {at + '.' if at else ''}{k[:40]}. Use {', '.join(known) or 'no input'}."
            wrong = problem_with(known[k], v, f"{at}.{k}" if at else k)
            if wrong:
                return wrong
        return None
    if kind == "array":
        if not isinstance(value, list):
            return f"{it} must be a list."
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            return f"{it} may have {schema['maxItems']} entries at most."
        for v in value:
            wrong = problem_with(schema["items"], v, at) if "items" in schema else None
            if wrong:
                return wrong
        return None
    if kind == "string":
        if not isinstance(value, str):
            return f"{it} must be text."
        if "enum" in schema and value not in schema["enum"]:
            return f"{it} must be one of: {', '.join(schema['enum'])}."
        if "minLength" in schema and len(value.strip()) < schema["minLength"]:
            return f"{it} is too short."
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            return f"{it} may have {schema['maxLength']} characters at most."
        return None
    if kind in ("integer", "number"):
        if not _number(value) or (kind == "integer" and value % 1):
            return f"{it} must be a {'whole ' if kind == 'integer' else ''}number."
        if "minimum" in schema and value < schema["minimum"]:
            return f"{it} must be {schema['minimum']} or more."
        if "maximum" in schema and value > schema["maximum"]:
            return f"{it} must be {schema['maximum']} or less."
        return None
    if kind == "boolean":
        return None if isinstance(value, bool) else f"{it} must be true or false."
    raise ValueError(f"The connector kit doesn't know the schema type {kind}")


def make_connector(*, name, title, instructions, tools, version="1.0.0", max_body=MAX_BODY):
    """The handler for the app's connector address. `max_body`: the longest request in bytes, for a tool that takes more than a question."""
    by_name = {t["name"]: t for t in tools}
    listed = [
        {
            "name": t["name"],
            "title": t["title"],
            "description": t["description"],
            # Said out loud, so an AI tool doesn't invent an input that would be refused.
            "inputSchema": {"additionalProperties": False, **t["inputSchema"]},
            "annotations": {"title": t["title"], "readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": bool(t.get("openWorld", False))},
        }
        for t in tools
    ]

    def answer(body, status=200, headers=None):
        # In ASCII: half a character (a lone surrogate) that came in can then go out too.
        raw = json.dumps(body, allow_nan=False, separators=(",", ":")).encode("ascii")
        return status, {"content-type": "application/json", "cache-control": "no-store", **(headers or {})}, raw

    def failed(id_, status, code, message, headers=None, data=None):
        error = {"code": code, "message": message, **({"data": data} if data else {})}
        return answer({"jsonrpc": "2.0", "id": id_, "error": error}, status, headers)

    def said(id_, text, is_error=False):
        result = {"content": [{"type": "text", "text": text}], **({"isError": True} if is_error else {})}
        return answer({"jsonrpc": "2.0", "id": id_, "result": result})

    def connector(method, authorization, read_body, *, address, member, ctx=None, on_error=None, console_url=CONSOLE, fetch=_fetch, now=None):
        """(status, headers, body) for one request. See the top of this file."""
        if member is not EVERYONE and not callable(member):
            # A setting that is missing must never read as "open to everyone".
            raise TypeError("`member` has to be a function, or EVERYONE.")
        on_error = on_error or (lambda _error, _where: None)
        if method != "POST":
            return failed(None, 405, -32000, f"This address of {title} is for SDD Console's connector.", {"allow": "POST"})
        try:
            sub = signed_call(authorization, address=address, console_url=console_url, fetch=fetch, now=now)
        except Exception as e:  # noqa: BLE001 - whatever it was, nobody gets in
            on_error(e, "sign-in")
            return failed(None, 503, -32000, "Who is asking can't be checked right now. Try again in a minute.")
        if not sub:
            return failed(None, 401, -32001, f"SDD Console didn't sign this call for this address. Add the SDD connector to your AI tool instead: {CONSOLE}/ai-tools")
        # Before anything of the request is read, so a stranger learns nothing but this.
        if member is not EVERYONE:
            try:
                theirs = member(sub)
            except Exception as e:  # noqa: BLE001
                on_error(e, "members")
                theirs = None
            if theirs is False:
                return failed(None, 403, -32001, f"This SDD account isn't a member of {title}.", data={"reason": "not_a_member"})
            if theirs is not True:
                return failed(None, 503, -32000, f"{title} can't tell right now who its members are. Try again in a minute.")
        raw = read_body(max_body + 1)
        if len(raw) > max_body:
            return failed(None, 413, -32600, "The request is too long.")
        try:
            msg = _json(raw)
        except (ValueError, RecursionError):
            return failed(None, 400, -32700, "The request isn't JSON.")
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            return failed(None, 400, -32600, "Send one JSON-RPC request.")
        if "id" not in msg:
            return 202, {"cache-control": "no-store"}, b""
        id_ = msg["id"] if isinstance(msg["id"], str) or _number(msg["id"]) else None
        params = msg["params"] if isinstance(msg.get("params"), dict) else {}
        what = msg["method"]
        if what == "ping":
            return answer({"jsonrpc": "2.0", "id": id_, "result": {}})
        if what == "initialize":
            asked = params.get("protocolVersion")
            result = {
                "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": name, "title": title, "version": version},
                "instructions": instructions,
            }
            return answer({"jsonrpc": "2.0", "id": id_, "result": result})
        if what == "tools/list":
            return answer({"jsonrpc": "2.0", "id": id_, "result": {"tools": listed}})
        if what != "tools/call":
            return failed(id_, 200, -32601, "There is no such method here.")
        tool = by_name.get(params["name"]) if isinstance(params.get("name"), str) else None
        if tool is None:
            return failed(id_, 200, -32602, "There is no tool with that name here.")
        args = params.get("arguments")
        args = {} if args is None else args
        wrong = problem_with(tool["inputSchema"], args)
        if wrong:
            return said(id_, wrong, True)
        try:
            result = tool["run"](args, ctx(sub) if ctx else {"sub": sub})
            text = json.dumps(_nulls(result), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            # Half a character (a lone surrogate) is written as JSON writes it, \uXXXX.
            return said(id_, text.encode("utf-8", "backslashreplace").decode("utf-8"))
        except Say as e:
            return said(id_, str(e), True)
        except Exception as e:  # noqa: BLE001
            on_error(e, tool["name"])
            return failed(id_, 500, -32603, "That couldn't be answered just now. Try again in a minute.")

    return connector
