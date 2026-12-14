"""SPINNER's sign-in gate: who may run an analysis on the hosted site.

When ``SPINNER_SIGN_IN=required`` is set, ``POST /api/analyze`` runs only for

* a partner or lab developer key (``X-API-Key``, unchanged from 1.143), or
* a person signed in with their SDD account whose SDD Console level reaches
  SPINNER and who has access to SPINNER in the Console.

Everyone else gets 401 (sign in) or 403 (not open to them yet) with the
addresses to sign in, join SDD, or ask for access. Without the variable the
service stays as it was (open, rate limited), so the code can ship before the
Keycloak clients and the server secret exist.

How a request is checked:

1. The page signs the person in with Keycloak (realm ``sdd``, public client
   ``spinner``, PKCE) and sends the access token as ``Authorization: Bearer``.
2. This module checks the token itself: RS256 signature against the realm's
   published keys, issuer, expiry, that it is an access token, and that it was
   issued to SPINNER's own client (``azp``). No third-party package is needed.
3. With its own server client (``spinner-service``) it asks SDD Console
   ``GET /api/v1/ladder`` (does the person's level reach SPINNER?) and
   ``GET /api/v1/access`` (is their access to SPINNER active?). A yes is kept
   for a minute per person, a no for 15 seconds.

If the Console can't be reached the request is refused (503), never let
through: sign-in is required, so the gate fails closed. Developer keys never
touch the Console and keep working through a Console outage.

Configuration (environment variables; the names match what SDD Console's
Admin > Apps > SPINNER > Setup page lists):

  SPINNER_SIGN_IN            ``required`` turns the gate on. Anything else: off.
  SDD_AUTH_ISSUER            Keycloak realm URL
                             (default https://auth.smartdrugdiscovery.org/realms/sdd).
  SDD_AUTH_CLIENT_ID         The page's sign-in client (default ``spinner``).
  SDD_APP                    SPINNER's id in the Console (default ``spinner``).
  SDD_CONSOLE_URL            Default https://console.smartdrugdiscovery.org.
  SDD_SERVICE_CLIENT_ID      Default ``spinner-service``.
  SDD_SERVICE_CLIENT_SECRET  From Keycloak, client spinner-service, Credentials
                             tab. Without it, signed-in people get 503.
  SPINNER_SITE               The site people sign in on
                             (default https://spinner.smartdrugdiscovery.org).
  SDD_AUTH_MFA_ACR           The sign-in levels that count as a second factor,
                             comma separated (default ``2``, as in the Console).
                             Used when the Console says SPINNER needs one.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_ISSUER = "https://auth.smartdrugdiscovery.org/realms/sdd"
DEFAULT_CONSOLE = "https://console.smartdrugdiscovery.org"
DEFAULT_SITE = "https://spinner.smartdrugdiscovery.org"

MIN_RSA_BITS = 2048  # Keycloak's realm keys are 2048-bit or larger
LEEWAY_S = 30  # clock skew allowed on exp / iat
DECISION_TTL_S = 60  # how long a yes from the Console is kept, per person
REFUSAL_TTL_S = 15  # a no is kept briefly, so joining in the Console shows up soon
KEYS_TTL_S = 600  # how long the realm's public keys are kept
KEYS_RETRY_S = 60  # the keys are fetched at most this often
KEYS_STALE_OK_S = 86400  # while SDD sign-in is unreachable, keys this recent still count
HTTP_TIMEOUT_S = 4.0

# DER prefix of a SHA-256 DigestInfo (RFC 8017, section 9.2, note 1).
_SHA256_DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")


class GateError(Exception):
    """A refusal: HTTP status, a short code for the page, and a sentence for people."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def settings() -> dict:
    env = os.environ.get
    console = (env("SDD_CONSOLE_URL") or DEFAULT_CONSOLE).strip().rstrip("/")
    app = (env("SDD_APP") or "spinner").strip()
    return {
        "required": (env("SPINNER_SIGN_IN") or "").strip().lower() == "required",
        "issuer": (env("SDD_AUTH_ISSUER") or DEFAULT_ISSUER).strip().rstrip("/"),
        "client_id": (env("SDD_AUTH_CLIENT_ID") or "spinner").strip(),
        "app": app,
        "console": console,
        "service_id": (env("SDD_SERVICE_CLIENT_ID") or f"{app}-service").strip(),
        "service_secret": (env("SDD_SERVICE_CLIENT_SECRET") or "").strip(),
        "site": (env("SPINNER_SITE") or DEFAULT_SITE).strip().rstrip("/"),
        "mfa_acr": [v.strip() for v in (env("SDD_AUTH_MFA_ACR") or "2").split(",") if v.strip()],
    }


def public_config(s: dict) -> dict:
    """What the page needs to sign people in. Nothing here is secret."""
    return {
        "sign_in": "required" if s["required"] else "off",
        "issuer": s["issuer"],
        "client_id": s["client_id"],
        "site": s["site"],
        "signup_url": f"{s['console']}/signup/{s['app']}",
        "join_url": f"{s['console']}/apps/{s['app']}/join",
        "more_url": f"{s['console']}/credits",
        "mfa_acr": s["mfa_acr"],
    }


def looks_like_jwt(value: str) -> bool:
    """A person's token (three base64url parts) rather than a developer key."""
    parts = value.split(".")
    return len(parts) == 3 and value.startswith("eyJ") and all(parts)


def bearer(headers) -> str:
    auth = (headers.get("Authorization", "") or "").strip()
    return auth[7:].strip() if auth.lower().startswith("bearer ") else ""


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


def _http_json(url: str, *, data: bytes | None = None, headers: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=data, headers=headers or {}, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode("utf-8") or "{}")
        except Exception:
            body = {}
        return exc.code, body


# ---------------------------------------------------------------------------
# The person's token
# ---------------------------------------------------------------------------


def _b64url(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def rs256_valid(n: int, e: int, signing_input: bytes, signature: bytes) -> bool:
    """RSASSA-PKCS1-v1_5 with SHA-256 (RFC 8017, 8.2.2), comparing the whole encoding."""
    if n.bit_length() < MIN_RSA_BITS or e < 3 or e % 2 == 0:
        return False
    k = (n.bit_length() + 7) // 8
    if len(signature) != k:
        return False
    s = int.from_bytes(signature, "big")
    if s >= n:
        return False
    em = pow(s, e, n).to_bytes(k, "big")
    t = _SHA256_DIGEST_INFO + hashlib.sha256(signing_input).digest()
    if k < len(t) + 11:
        return False
    expected = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return hmac.compare_digest(em, expected)


_keys_lock = threading.Lock()
_keys: dict = {"issuer": None, "at": 0.0, "tried": 0.0, "by_kid": {}}


def _realm_keys(issuer: str, now: float, *, refresh: bool = False) -> dict:
    with _keys_lock:
        same = _keys["issuer"] == issuer
        if same and not refresh and now - _keys["at"] < KEYS_TTL_S:
            return _keys["by_kid"]
        # Ask Keycloak at most once a minute, whether for a stale list or an unknown key id.
        if same and _keys["by_kid"] and now - _keys["tried"] < KEYS_RETRY_S:
            return _keys["by_kid"]
        _keys["tried"] = now
        try:
            status, body = _http_json(f"{issuer}/protocol/openid-connect/certs")
        except Exception:
            status, body = 0, None
        if status != 200 or not isinstance(body, dict):
            # SDD sign-in is down: keys it published within the last day still check signatures.
            if same and _keys["by_kid"] and now - _keys["at"] < KEYS_STALE_OK_S:
                return _keys["by_kid"]
            raise GateError(503, "unavailable", "SPINNER can't reach SDD sign-in right now. Try again in a minute.")
        by_kid = {}
        for k in (body.get("keys") if isinstance(body, dict) and isinstance(body.get("keys"), list) else []):
            if not isinstance(k, dict):
                continue
            if k.get("kty") != "RSA" or k.get("use", "sig") != "sig" or k.get("alg", "RS256") != "RS256":
                continue
            try:
                by_kid[k.get("kid", "")] = (int.from_bytes(_b64url(k["n"]), "big"), int.from_bytes(_b64url(k["e"]), "big"))
            except Exception:
                continue
        if not by_kid:
            # An answer with no usable key is no answer: keep recent keys, as when it is down.
            if same and _keys["by_kid"] and now - _keys["at"] < KEYS_STALE_OK_S:
                return _keys["by_kid"]
            raise GateError(503, "unavailable", "SPINNER can't reach SDD sign-in right now. Try again in a minute.")
        _keys.update(issuer=issuer, at=now, by_kid=by_kid)
        return by_kid


def verify_token(token: str, s: dict, now: float | None = None) -> dict:
    """The token's claims, if it is a current SDD access token issued to SPINNER."""
    now = time.time() if now is None else now
    bad = GateError(401, "sign_in", "Your sign-in has ended. Sign in again to use SPINNER.")
    try:
        h64, p64, s64 = token.split(".")
        header = json.loads(_b64url(h64))
        claims = json.loads(_b64url(p64))
        signature = _b64url(s64)
    except Exception:
        raise bad from None
    if not isinstance(header, dict) or not isinstance(claims, dict) or header.get("alg") != "RS256":
        raise bad
    kid = header.get("kid", "")
    if not isinstance(kid, str):
        raise bad
    keys = _realm_keys(s["issuer"], now)
    if kid not in keys:
        keys = _realm_keys(s["issuer"], now, refresh=True)
    if kid not in keys:
        raise bad
    n, e = keys[kid]
    if not rs256_valid(n, e, f"{h64}.{p64}".encode("ascii"), signature):
        raise bad
    exp, iat = claims.get("exp"), claims.get("iat")
    if claims.get("iss") != s["issuer"]:
        raise bad
    if not isinstance(exp, (int, float)) or exp + LEEWAY_S < now:
        raise bad
    if isinstance(iat, (int, float)) and iat - LEEWAY_S > now:
        raise bad
    # Keycloak marks access tokens "Bearer"; an ID token ("ID") or refresh token never passes.
    if str(claims.get("typ", "Bearer")).lower() != "bearer":
        raise bad
    # Issued to SPINNER's own sign-in client, not to another SDD app.
    if claims.get("azp") != s["client_id"]:
        raise bad
    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub or len(sub) > 200:
        raise bad
    return claims


# ---------------------------------------------------------------------------
# SDD Console: level and access
# ---------------------------------------------------------------------------

_service_lock = threading.Lock()
_service: dict = {"token": None, "exp": 0.0, "for": None}
_decisions_lock = threading.Lock()
_decisions: dict = {}


def _service_token(s: dict, now: float, *, renew: bool = False) -> str:
    if not s["service_secret"]:
        raise GateError(503, "not_set_up", "SPINNER's sign-in isn't fully set up yet. Try again later.")
    who = (s["issuer"], s["service_id"])
    with _service_lock:
        if not renew and _service["for"] == who and _service["token"] and _service["exp"] - 30 > now:
            return _service["token"]
        data = urllib.parse.urlencode(
            {"grant_type": "client_credentials", "client_id": s["service_id"], "client_secret": s["service_secret"]}
        ).encode("ascii")
        try:
            status, body = _http_json(
                f"{s['issuer']}/protocol/openid-connect/token",
                data=data,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        except Exception as exc:
            raise GateError(503, "unavailable", "SPINNER can't check your access right now. Try again in a minute.") from exc
        token = body.get("access_token") if status == 200 and isinstance(body, dict) else None
        if not isinstance(token, str) or not token:
            raise GateError(503, "unavailable", "SPINNER can't check your access right now. Try again in a minute.")
        try:
            lifetime = float(body.get("expires_in", 60))
        except (TypeError, ValueError):
            lifetime = 60.0
        _service.update(token=token, exp=now + lifetime, **{"for": who})
        return token


def _console_get(s: dict, path: str, params: dict, now: float) -> dict:
    url = f"{s['console']}{path}?{urllib.parse.urlencode(params)}"
    for attempt in range(2):
        token = _service_token(s, now, renew=attempt > 0)
        try:
            status, body = _http_json(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
        except Exception as exc:
            raise GateError(503, "unavailable", "SPINNER can't check your access right now. Try again in a minute.") from exc
        if status == 401 and attempt == 0:
            continue  # the cached server token may have been revoked; get a new one once
        if status != 200 or not isinstance(body, dict):
            raise GateError(503, "unavailable", "SPINNER can't check your access right now. Try again in a minute.")
        return body
    raise GateError(503, "unavailable", "SPINNER can't check your access right now. Try again in a minute.")


def decide(sub: str, s: dict, now: float | None = None) -> dict:
    """Whether this person may use SPINNER, from the Console. Raises GateError if not."""
    now = time.time() if now is None else now
    key = (s["console"], s["app"], sub)
    with _decisions_lock:
        hit = _decisions.get(key)
        if hit and hit[0] > now:
            return _replay(hit[1])
    ladder = _console_get(s, "/api/v1/ladder", {"app": s["app"], "account": sub}, now)
    access = _console_get(s, "/api/v1/access", {"account": sub, "app": s["app"]}, now)
    rows = access.get("access")
    row = next((r for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict) and r.get("app") == s["app"]), None)
    state = row.get("state") if row else None
    level = ladder.get("level")
    if state == "paused":
        outcome = {"allowed": False, "status": 403, "code": "paused", "message": "SPINNER is paused right now. Try again later.", "level": level}
    elif state == "suspended":
        outcome = {"allowed": False, "status": 403, "code": "suspended", "message": "Your access to SPINNER is suspended. Contact SDD's admins.", "level": level}
    elif not ladder.get("this_app") and level in ("developer", "admin"):
        # Their level reaches every app SPINNER could ask for, so the Console has paused SPINNER.
        outcome = {"allowed": False, "status": 403, "code": "paused", "message": "SPINNER is paused right now. Try again later.", "level": level}
    elif not ladder.get("this_app"):
        outcome = {"allowed": False, "status": 403, "code": "level", "message": "SPINNER isn't open to your SDD account's level yet.", "level": level}
    elif state != "active":
        outcome = {"allowed": False, "status": 403, "code": "join", "message": "Join SPINNER in SDD Console first: it takes one click.", "level": level}
    else:
        # The Console's "ask for a second factor" setting for SPINNER: the app enforces it (person()).
        outcome = {"allowed": True, "status": 200, "code": "ok", "message": "", "level": level, "second_factor": bool(row.get("second_factor_required"))}
    with _decisions_lock:
        if len(_decisions) > 5000:
            _decisions.clear()
        _decisions[key] = (now + (DECISION_TTL_S if outcome["allowed"] else REFUSAL_TTL_S), outcome)
    return _replay(outcome)


def _replay(outcome: dict) -> dict:
    if not outcome["allowed"]:
        raise GateError(outcome["status"], outcome["code"], outcome["message"])
    return dict(outcome)


def person(headers, s: dict, now: float | None = None) -> dict:
    """The signed-in person behind this request, checked against the Console.

    Returns {"sub", "name", "level"}; raises GateError (401 / 403 / 503) otherwise.
    """
    token = bearer(headers)
    if not token or not looks_like_jwt(token):
        raise GateError(401, "sign_in", "Sign in with your SDD account to use SPINNER.")
    try:
        claims = verify_token(token, s, now)
        outcome = decide(claims["sub"], s, now)
    except GateError:
        raise
    except Exception as exc:  # an answer of an unexpected shape: refuse, with a reason, never run
        raise GateError(503, "unavailable", "SPINNER can't check your access right now. Try again in a minute.") from exc
    require_second_factor(claims, outcome, s)
    name = claims.get("name") or claims.get("preferred_username") or ""
    return {"sub": claims["sub"], "name": str(name)[:120], "level": outcome.get("level")}


def require_second_factor(claims: dict, outcome: dict, s: dict) -> None:
    """When the Console asks for a second factor for SPINNER, the sign-in must have used one."""
    if outcome.get("second_factor") and str(claims.get("acr", "")) not in s["mfa_acr"]:
        raise GateError(401, "second_factor", "SPINNER asks for a second sign-in step. Sign in again with your second factor.")


def refusal(err: GateError, s: dict) -> dict:
    """The JSON body of a refusal: the sentence, its code, and where to go next."""
    return {"error": err.message, "code": err.code, "signIn": public_config(s)}


def _reset_for_tests() -> None:
    with _keys_lock:
        _keys.update(issuer=None, at=0.0, tried=0.0, by_kid={})
    with _service_lock:
        _service.update(token=None, exp=0.0, **{"for": None})
    with _decisions_lock:
        _decisions.clear()
