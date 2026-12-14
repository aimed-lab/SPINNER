"""GET /api/me: how SPINNER's page signs people in, and whether this person may use it.

Without a token it answers only the sign-in settings (nothing secret):

    {"signIn": {"sign_in": "required" | "off", "issuer", "client_id", "site",
                "signup_url", "join_url", "more_url"}, "signedIn": false}

With ``Authorization: Bearer <SDD access token>`` it also checks the person the
same way POST /api/analyze does (src/spinner/sdd_gate.py):

    {"signIn": {...}, "signedIn": true, "allowed": true, "name": "...", "level": "developer"}
    {"signIn": {...}, "signedIn": true, "allowed": false, "code": "join", "error": "..."}

A token that no longer checks out answers 401 with code "sign_in", so the page
signs the person in again. Same-site only: no CORS headers.
"""

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from spinner import sdd_gate  # noqa: E402


def answer(headers) -> tuple[int, dict]:
    s = sdd_gate.settings()
    base = {"signIn": sdd_gate.public_config(s)}
    token = sdd_gate.bearer(headers)
    if not token or not sdd_gate.looks_like_jwt(token):
        return 200, {**base, "signedIn": False, "allowed": not s["required"]}
    try:
        claims = sdd_gate.verify_token(token, s)
    except sdd_gate.GateError as err:
        return err.status, {**base, "signedIn": False, "allowed": False, "code": err.code, "error": err.message}
    except Exception:
        return 503, {**base, "signedIn": False, "allowed": False, "code": "unavailable", "error": "SPINNER can't check your sign-in right now."}
    name = str(claims.get("name") or claims.get("preferred_username") or "")[:120]
    if not s["required"]:
        return 200, {**base, "signedIn": True, "allowed": True, "name": name}
    try:
        outcome = sdd_gate.decide(claims["sub"], s)
        sdd_gate.require_second_factor(claims, outcome, s)
    except sdd_gate.GateError as err:
        # Not open to them (403), or a second factor needed: one answer the page reads and explains.
        status = 200 if err.status == 403 or err.code == "second_factor" else err.status
        return status, {**base, "signedIn": True, "allowed": False, "name": name, "code": err.code, "error": err.message}
    except Exception:
        return 503, {**base, "signedIn": True, "allowed": False, "name": name, "code": "unavailable", "error": "SPINNER can't check your access right now."}
    return 200, {**base, "signedIn": True, "allowed": True, "name": name, "level": outcome.get("level")}


class handler(BaseHTTPRequestHandler):
    server_version = "SpinnerVercel/0.3"

    def log_message(self, format, *args):  # noqa: A002
        return

    def do_GET(self):
        status, payload = answer(self.headers)
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Vary", "Authorization")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.send_response(int(HTTPStatus.METHOD_NOT_ALLOWED))
        self.send_header("Allow", "GET")
        self.send_header("Content-Length", "0")
        self.end_headers()
