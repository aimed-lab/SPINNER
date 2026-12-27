"""What SDD Console says about this app and the people in it, for SDD's Python apps.

Every rule about members, levels and limits is SDD Console's (aimed-lab/sdd-console,
docs/network-policy.md, decisions D-59, D-112 and D-114). An app asks here and does as it is told:

* ``caps()``: what a visitor may ask of an SDD site in an hour, a day, a week and a month.
* ``paused()``: whether an admin paused this app in SDD Console.
* ``open_to(account)``: whether this app is open to someone, by their Keycloak ``sub``.

It keeps the last answers, so an app goes on as it was last told while the console can't answer.
Someone the console never answered about is ``None``: the app must not let them on without asking.

``caps()`` needs no key. The others need the app's service client (``<slug>-service`` in the SDD
realm): SDD_CONSOLE_CLIENT_ID and SDD_CONSOLE_CLIENT_SECRET. Standard library only.

This app uses no credits. One that does must also spend through the console before it works: the
helper for that is docs/kit/sdd-credits.ts in sdd-console. SPINNER and SPARCq have the same copy of
this file: change both.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, Optional, Tuple

CONSOLE_URL = "https://console.smartdrugdiscovery.org"
TOKEN_URL = "https://auth.smartdrugdiscovery.org/realms/sdd/protocol/openid-connect/token"
TIMEOUT_S = 2.5
#: Ask again this soon when the console didn't answer.
RETRY_S = 60
#: How long an answer about one person stands before it is asked again.
PERSON_S = 300

# The caps until SDD Console says otherwise. Don't change them here: an admin does, in SDD Console.
CAPS_UNTIL_CONSOLE_SAYS = {"hour": 100, "day": 200, "week": 500, "month": 2000}


def _client_from_env() -> Optional[Tuple[str, str]]:
    cid = os.environ.get("SDD_CONSOLE_CLIENT_ID", "")
    secret = os.environ.get("SDD_CONSOLE_CLIENT_SECRET", "")
    return (cid, secret) if cid and secret else None


def _fetch(method: str, url: str, headers: dict, body: Optional[bytes]) -> Tuple[int, object]:
    """(status, the JSON it answered or None). Raises OSError when there is no answer."""
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, None


class SddNetwork:
    def __init__(
        self,
        app: str,
        client: Callable[[], Optional[Tuple[str, str]]] = _client_from_env,
        console_url: str = "",
        token_url: str = "",
        fetch=_fetch,
        now: Callable[[], float] = time.time,
        log: Callable[[str], None] = lambda m: print(m, file=sys.stderr, flush=True),
    ):
        self.app = app
        self._client = client
        self._console = (console_url or os.environ.get("SDD_CONSOLE_URL") or CONSOLE_URL).rstrip("/")
        self._token_url = token_url or os.environ.get("SDD_AUTH_TOKEN_URL") or TOKEN_URL
        self._fetch = fetch
        self._now = now
        self._log = log
        self._token: Optional[Tuple[str, float]] = None
        self._caps = dict(CAPS_UNTIL_CONSOLE_SAYS)
        self._caps_due = 0.0
        self._paused = False
        self._policy_due = 0.0
        self._people: dict = {}  # account -> (open to them, ask again at)

    @property
    def configured(self) -> bool:
        """The service client is set. Without it nobody can be asked about."""
        return self._client() is not None

    # ── asking ──────────────────────────────────────────────────────────────

    def _bearer(self) -> Optional[str]:
        client = self._client()
        if not client:
            return None
        if self._token and self._token[1] > self._now():
            return self._token[0]
        form = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": client[0], "client_secret": client[1]})
        status, j = self._fetch("POST", self._token_url, {"Content-Type": "application/x-www-form-urlencoded"}, form.encode())
        if status != 200 or not isinstance(j, dict) or not j.get("access_token"):
            self._log(f"[sdd-network] no token from SDD sign-in ({status})")
            return None
        self._token = (j["access_token"], self._now() + max(int(j.get("expires_in") or 60) - 30, 10))
        return self._token[0]

    def _get(self, path: str, signed: bool = True) -> Optional[dict]:
        """The console's own answer, or None: it can't be reached, refused, or something else answered."""
        try:
            headers = {"Accept": "application/json"}
            if signed:
                token = self._bearer()
                if not token:
                    return None
                headers["Authorization"] = f"Bearer {token}"
            status, body = self._fetch("GET", self._console + path, headers, None)
        except Exception as e:  # noqa: BLE001 - whatever broke, the last answer stands
            self._log(f"[sdd-network] SDD Console can't be reached ({type(e).__name__}); going on with its last answer")
            return None
        if status == 401:
            self._token = None  # the secret may have been changed: a new token next time
        if status != 200 or not isinstance(body, dict):
            self._log(f"[sdd-network] SDD Console answered {status} to {path.split('?')[0]}")
            return None
        return body

    # ── what it says ────────────────────────────────────────────────────────

    def caps(self) -> dict:
        """{"hour": n, "day": n, "week": n, "month": n}: requests from one visitor, in UTC windows."""
        if self._now() >= self._caps_due:
            a = self._get("/api/v1/limits", signed=False)
            new = {w: a.get(f"free_per_{w}") for w in self._caps} if a else {}
            good = bool(new) and all(isinstance(n, int) and not isinstance(n, bool) and n >= 0 for n in new.values())
            if good:
                self._caps = new
            self._caps_due = self._now() + (3600 if good else RETRY_S)
        return dict(self._caps)

    def paused(self) -> bool:
        """An admin paused this app: nobody uses it now. Reads the policy when it is due (every hour)."""
        if self._now() >= self._policy_due:
            p = self._get("/api/v1/policy")
            part = p.get("app") if p else None
            if isinstance(part, dict) and isinstance(part.get("state"), str):
                self._paused = part["state"] == "paused"
                self._policy_due = self._now() + max(int(p.get("refresh_after_s") or 3600), RETRY_S)
            else:
                self._policy_due = self._now() + RETRY_S
        return self._paused

    def open_to(self, account: str) -> Optional[bool]:
        """Is this app open to them? By their Keycloak sub. None: the console never said."""
        known, due = self._people.get(account, (None, 0.0))
        if self._now() < due:
            return known
        a = self._get(f"/api/v1/ladder?{urllib.parse.urlencode({'app': self.app, 'account': account})}")
        if a and isinstance(a.get("this_app"), bool):
            known, due = a["this_app"], self._now() + PERSON_S
        else:
            due = self._now() + RETRY_S
        if len(self._people) > 10_000:
            self._people.clear()
        self._people[account] = (known, due)
        return known
