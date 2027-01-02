"""Vercel serverless entry point for SPINNER in the SDD connector: POST /api/connector.

Only SDD Console can call it (src/spinner/connector.py says how). The visitor limits of api/analyze.py
don't apply: every call is signed by the console, which counts them by person, and one that isn't is
answered with a 401 before anything of it is read. An admin's pause does apply.

It needs the same service client as the limits, SDD_CONSOLE_CLIENT_ID and SDD_CONSOLE_CLIENT_SECRET:
without it nobody can be asked about, and everybody gets a 503.
"""

from http.server import BaseHTTPRequestHandler
import json
import os
import sys

# The code lives in the repo's src/ package; make it importable.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from spinner.connector import Members, answer  # noqa: E402

NETWORK = Members("spinner")


class handler(BaseHTTPRequestHandler):
    server_version = "SpinnerVercel/0.3"

    def log_message(self, format, *args):  # noqa: A002
        return

    def _body(self, most):
        # Never more than was sent, or the read waits for the rest.
        try:
            sent = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            sent = 0
        return self.rfile.read(max(0, min(most, sent)))

    def _answer(self):
        if NETWORK.paused():
            error = {"jsonrpc": "2.0", "id": None, "error": {"code": -32000, "message": "SPINNER is paused right now."}}
            status, headers, body = 503, {"content-type": "application/json", "cache-control": "no-store"}, json.dumps(error).encode()
        else:
            status, headers, body = answer(self.command, self.headers.get("Authorization"), self._body, network=NETWORK)
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _answer
