"""Required sign-in (src/spinner/sdd_gate.py, api/analyze.py, api/me.py).

No network: SDD sign-in (Keycloak) and SDD Console are stood in for by a fake
router, and tokens are signed with an RSA key made here in pure Python.
"""

import base64
import hashlib
import importlib.util
import io
import json
import os
import random
import sys
import types

import pytest

HERE = os.path.dirname(__file__)
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "src"))

from spinner import sdd_gate  # noqa: E402

ISSUER = "https://auth.example.org/realms/sdd"
CONSOLE = "https://console.example.org"


# ---------------------------------------------------------------------------
# A test RSA key and token signer (pure Python, 1024-bit to stay quick)
# ---------------------------------------------------------------------------


def _is_probable_prime(n, rng):
    if n < 4:
        return n in (2, 3)
    for p in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if n % p == 0:
            return n == p
    d, r = n - 1, 0
    while d % 2 == 0:
        d //= 2
        r += 1
    for _ in range(24):
        x = pow(rng.randrange(2, n - 2), d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _prime(bits, rng):
    while True:
        c = rng.getrandbits(bits) | (1 << (bits - 1)) | 1
        if _is_probable_prime(c, rng):
            return c


def _make_key(seed, bits=1024):
    rng = random.Random(seed)
    e = 65537
    while True:
        p, q = _prime(bits // 2, rng), _prime(bits // 2, rng)
        phi = (p - 1) * (q - 1)
        if p != q and phi % e and (p * q).bit_length() == bits:
            return p * q, e, pow(e, -1, phi)


KEY = _make_key(1)
OTHER_KEY = _make_key(2)


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _sign(n, d, data):
    k = (n.bit_length() + 7) // 8
    t = sdd_gate._SHA256_DIGEST_INFO + hashlib.sha256(data).digest()
    em = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return pow(int.from_bytes(em, "big"), d, n).to_bytes(k, "big")


def token(claims=None, *, key=KEY, kid="k1", alg="RS256", now=1_000_000):
    body = {"iss": ISSUER, "sub": "person-1", "azp": "spinner", "typ": "Bearer", "exp": now + 300, "iat": now, "name": "Ada Lovelace"}
    body.update(claims or {})
    body = {k: v for k, v in body.items() if v is not None}
    h = _b64(json.dumps({"alg": alg, "kid": kid, "typ": "JWT"}).encode())
    p = _b64(json.dumps(body).encode())
    n, _e, d = key
    return f"{h}.{p}.{_b64(_sign(n, d, f'{h}.{p}'.encode()))}"


def jwk(key=KEY, kid="k1"):
    n, e, _d = key
    nb = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return {"kty": "RSA", "kid": kid, "use": "sig", "alg": "RS256", "n": _b64(nb), "e": _b64(e.to_bytes(3, "big"))}


# ---------------------------------------------------------------------------
# A fake SDD sign-in and Console
# ---------------------------------------------------------------------------


class Fake:
    def __init__(self):
        self.calls = []
        self.keys = [jwk()]
        self.level = "developer"
        self.this_app = True
        self.access = [{"app": "spinner", "state": "active", "roles": ["member"]}]
        self.console_status = 200
        self.service_status = 200
        self.reject_service_token_once = False

    def __call__(self, url, *, data=None, headers=None):
        self.calls.append(url)
        headers = headers or {}
        if url == f"{ISSUER}/protocol/openid-connect/certs":
            return 200, {"keys": self.keys}
        if url == f"{ISSUER}/protocol/openid-connect/token":
            assert b"grant_type=client_credentials" in data and b"client_id=spinner-service" in data
            if self.service_status != 200:
                return self.service_status, {"error": "unauthorized_client"}
            return 200, {"access_token": f"svc-{len(self.calls)}", "expires_in": 300}
        if url.startswith(CONSOLE):
            assert headers.get("Authorization", "").startswith("Bearer svc-")
            if self.reject_service_token_once:
                self.reject_service_token_once = False
                return 401, {"error": {"code": "unauthorized"}}
            if self.console_status != 200:
                return self.console_status, {}
            if url.startswith(f"{CONSOLE}/api/v1/ladder?"):
                assert "app=spinner" in url and "account=" in url
                return 200, {"level": self.level, "this_app": self.this_app, "menu": True, "apps": []}
            if url.startswith(f"{CONSOLE}/api/v1/access?"):
                return 200, {"account": "person-1", "access": self.access}
        raise AssertionError(f"unexpected call {url}")


@pytest.fixture
def fake(monkeypatch):
    f = Fake()
    monkeypatch.setattr(sdd_gate, "_http_json", f)
    monkeypatch.setattr(sdd_gate, "MIN_RSA_BITS", 1024)
    for name in list(os.environ):
        if name.startswith(("SDD_", "SPINNER_")):
            monkeypatch.delenv(name)
    monkeypatch.setenv("SDD_AUTH_ISSUER", ISSUER)
    monkeypatch.setenv("SDD_CONSOLE_URL", CONSOLE)
    monkeypatch.setenv("SDD_SERVICE_CLIENT_SECRET", "test-secret")
    monkeypatch.setenv("SPINNER_SIGN_IN", "required")
    sdd_gate._reset_for_tests()
    yield f
    sdd_gate._reset_for_tests()


def s():
    return sdd_gate.settings()


# ---------------------------------------------------------------------------
# The signature check
# ---------------------------------------------------------------------------


def test_signature_matches_a_real_library_when_one_is_installed():
    crypto = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.rsa")
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    private = crypto.generate_private_key(public_exponent=65537, key_size=2048)
    nums = private.public_key().public_numbers()
    data = b"header.payload"
    sig = private.sign(data, padding.PKCS1v15(), hashes.SHA256())
    assert sdd_gate.rs256_valid(nums.n, nums.e, data, sig)
    assert not sdd_gate.rs256_valid(nums.n, nums.e, b"header.payloaD", sig)
    # A PSS signature by the same key is not PKCS#1 v1.5 and must not pass.
    pss = private.sign(data, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32), hashes.SHA256())
    assert not sdd_gate.rs256_valid(nums.n, nums.e, data, pss)
    assert serialization  # imported for the side effect of checking the install


def test_small_keys_are_refused_by_default():
    n, e, d = KEY
    data = b"x.y"
    assert sdd_gate.MIN_RSA_BITS == 2048
    assert not sdd_gate.rs256_valid(n, e, data, _sign(n, d, data))


# ---------------------------------------------------------------------------
# The person's token
# ---------------------------------------------------------------------------


def test_a_current_spinner_token_passes(fake):
    claims = sdd_gate.verify_token(token(), s(), now=1_000_000)
    assert claims["sub"] == "person-1"


@pytest.mark.parametrize(
    "change",
    [
        {"azp": "studio"},  # another SDD app's token
        {"iss": "https://evil.example.org/realms/sdd"},
        {"exp": 1_000_000 - 120},  # ended (past the 30 s leeway)
        {"typ": "ID"},  # an ID token is not an access token
        {"typ": "Refresh"},
        {"sub": ""},
        {"sub": None},
        {"iat": 1_000_000 + 600},  # issued in the future
    ],
)
def test_wrong_tokens_are_refused(fake, change):
    with pytest.raises(sdd_gate.GateError) as err:
        sdd_gate.verify_token(token(change), s(), now=1_000_000)
    assert err.value.status == 401 and err.value.code == "sign_in"


def test_a_token_signed_by_another_key_is_refused(fake):
    with pytest.raises(sdd_gate.GateError):
        sdd_gate.verify_token(token(key=OTHER_KEY), s(), now=1_000_000)


def test_alg_none_and_tampering_are_refused(fake):
    good = token()
    h, p, sig = good.split(".")
    none_header = _b64(json.dumps({"alg": "none", "kid": "k1"}).encode())
    forged = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
    forged["sub"] = "someone-else"
    for bad in (f"{none_header}.{p}.", f"{none_header}.{p}.{sig}", f"{h}.{_b64(json.dumps(forged).encode())}.{sig}", "not-a-token", f"{h}.{p}"):
        with pytest.raises(sdd_gate.GateError):
            sdd_gate.verify_token(bad, s(), now=1_000_000)


def test_an_unknown_key_id_refetches_the_keys_once(fake):
    sdd_gate.verify_token(token(), s(), now=1_000_000)
    fake.keys.append(jwk(OTHER_KEY, "k2"))  # Keycloak rotated in a new key
    sdd_gate.verify_token(token(key=OTHER_KEY, kid="k2"), s(), now=1_000_100)
    certs = [c for c in fake.calls if c.endswith("/certs")]
    assert len(certs) == 2
    with pytest.raises(sdd_gate.GateError):
        sdd_gate.verify_token(token(kid="k9"), s(), now=1_000_110)  # within the retry window: no refetch
    assert len([c for c in fake.calls if c.endswith("/certs")]) == 2


# ---------------------------------------------------------------------------
# The Console's answer
# ---------------------------------------------------------------------------


def test_level_and_active_access_let_someone_in(fake):
    assert sdd_gate.decide("person-1", s(), now=1_000_000)["allowed"]


@pytest.mark.parametrize(
    "setup, code",
    [
        (lambda f: (setattr(f, "this_app", False), setattr(f, "level", "card")), "level"),
        # A developer whose level reaches SPINNER, told it isn't for them: the Console paused it.
        (lambda f: (setattr(f, "this_app", False), setattr(f, "access", [])), "paused"),
        (lambda f: setattr(f, "access", []), "join"),
        (lambda f: setattr(f, "access", [{"app": "spinner", "state": "invited"}]), "join"),
        (lambda f: setattr(f, "access", [{"app": "spinner", "state": "suspended"}]), "suspended"),
        (lambda f: setattr(f, "access", [{"app": "spinner", "state": "paused"}]), "paused"),
        (lambda f: setattr(f, "access", [{"app": "studio", "state": "active"}]), "join"),
    ],
)
def test_refusals_say_why(fake, setup, code):
    setup(fake)
    with pytest.raises(sdd_gate.GateError) as err:
        sdd_gate.decide("person-1", s(), now=1_000_000)
    assert err.value.status == 403 and err.value.code == code


def test_answers_are_kept_a_minute_and_refusals_15_seconds(fake):
    sdd_gate.decide("person-1", s(), now=1_000_000)
    n = len(fake.calls)
    sdd_gate.decide("person-1", s(), now=1_000_059)
    assert len(fake.calls) == n
    sdd_gate.decide("person-1", s(), now=1_000_061)
    assert len(fake.calls) > n

    fake.access = []
    with pytest.raises(sdd_gate.GateError):
        sdd_gate.decide("person-2", s(), now=1_000_100)
    fake.access = [{"app": "spinner", "state": "active"}]  # they joined in the Console
    with pytest.raises(sdd_gate.GateError):
        sdd_gate.decide("person-2", s(), now=1_000_110)  # still the kept no
    assert sdd_gate.decide("person-2", s(), now=1_000_116)["allowed"]


def test_a_console_outage_refuses_and_is_not_kept(fake):
    fake.console_status = 502
    with pytest.raises(sdd_gate.GateError) as err:
        sdd_gate.decide("person-1", s(), now=1_000_000)
    assert err.value.status == 503 and err.value.code == "unavailable"
    fake.console_status = 200
    assert sdd_gate.decide("person-1", s(), now=1_000_001)["allowed"]


def test_without_the_server_secret_it_says_so(fake, monkeypatch):
    monkeypatch.delenv("SDD_SERVICE_CLIENT_SECRET")
    with pytest.raises(sdd_gate.GateError) as err:
        sdd_gate.decide("person-1", s(), now=1_000_000)
    assert err.value.status == 503 and err.value.code == "not_set_up"


def test_a_refused_server_token_is_renewed_once(fake):
    fake.reject_service_token_once = True
    assert sdd_gate.decide("person-1", s(), now=1_000_000)["allowed"]
    assert len([c for c in fake.calls if c.endswith("/token")]) == 2


def test_the_server_token_is_reused(fake):
    sdd_gate.decide("person-1", s(), now=1_000_000)
    sdd_gate.decide("person-2", s(), now=1_000_001)
    assert len([c for c in fake.calls if c.endswith("/token")]) == 1


# ---------------------------------------------------------------------------
# api/analyze.py and api/me.py
# ---------------------------------------------------------------------------


def _load(name, monkeypatch):
    stub = types.ModuleType("spinner.webapp")
    stub.analyze_edges_text = lambda text, **k: {"ok": True, "text": text}
    monkeypatch.setitem(sys.modules, "spinner.webapp", stub)
    spec = importlib.util.spec_from_file_location(f"spinner_api_{name}", os.path.join(ROOT, "api", f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _post(mod, headers, body=b'{"text":"A\\tB\\t0.9"}'):
    h = mod.handler.__new__(mod.handler)
    h.headers = {"Content-Length": str(len(body)), **headers}
    h.rfile = io.BytesIO(body)
    h.wfile = io.BytesIO()
    h.request_version = "HTTP/1.1"
    h.requestline = "POST /api/analyze HTTP/1.1"
    h.command = "POST"
    h.client_address = ("203.0.113.9", 0)
    h.do_POST()
    raw = h.wfile.getvalue().decode("utf-8")
    head, _, payload = raw.partition("\r\n\r\n")
    return int(head.split(" ")[1]), head, json.loads(payload)


@pytest.fixture
def analyze(fake, monkeypatch):
    mod = _load("analyze", monkeypatch)
    monkeypatch.setenv("SPINNER_API_KEYS", "spnr_partner:sdd-targets")
    monkeypatch.setattr(mod, "_check_rate", lambda bucket, limit: (True, limit, 0))
    return mod


def test_no_sign_in_gets_401_with_where_to_sign_in(analyze, fake):
    status, head, body = _post(analyze, {})
    assert status == 401 and body["code"] == "sign_in"
    assert "WWW-Authenticate: Bearer" in head
    assert body["signIn"]["sign_in"] == "required" and body["signIn"]["client_id"] == "spinner"
    assert body["signIn"]["join_url"] == f"{CONSOLE}/apps/spinner/join"
    assert not [c for c in fake.calls if c.startswith(CONSOLE)]


def test_partner_keys_keep_working_without_the_console(analyze, fake):
    fake.console_status = 500  # even through a Console outage
    for headers in ({"X-API-Key": "spnr_partner"}, {"Authorization": "Bearer spnr_partner"}):
        status, head, body = _post(analyze, headers)
        assert status == 200 and body["ok"]
        assert "X-RateLimit-Bypass: api-key" in head
    assert not [c for c in fake.calls if c.startswith(CONSOLE)]


def test_an_unknown_key_is_not_a_way_in(analyze):
    status, _head, body = _post(analyze, {"X-API-Key": "spnr_guess"})
    assert status == 401 and body["code"] == "sign_in"


def test_a_signed_in_member_runs_and_is_limited_per_account(analyze, monkeypatch):
    buckets = []
    monkeypatch.setattr(analyze, "_check_rate", lambda bucket, limit: (buckets.append(bucket), (True, limit, 0))[1])
    monkeypatch.setattr(sdd_gate.time, "time", lambda: 1_000_000)
    status, _head, body = _post(analyze, {"Authorization": f"Bearer {token()}"})
    assert status == 200 and body["ok"]
    assert buckets == ["sub:person-1"]


def test_a_signed_in_person_without_access_gets_403(analyze, fake, monkeypatch):
    fake.access = []
    monkeypatch.setattr(sdd_gate.time, "time", lambda: 1_000_000)
    status, _head, body = _post(analyze, {"Authorization": f"Bearer {token()}"})
    assert status == 403 and body["code"] == "join"


def test_with_sign_in_off_it_stays_open(analyze, fake, monkeypatch):
    monkeypatch.delenv("SPINNER_SIGN_IN")
    status, _head, body = _post(analyze, {})
    assert status == 200 and body["ok"]
    assert fake.calls == []


def test_me_tells_the_page_how_to_sign_in(fake, monkeypatch):
    me = _load("me", monkeypatch)
    status, body = me.answer({})
    assert status == 200 and body["signedIn"] is False and body["allowed"] is False
    assert body["signIn"]["issuer"] == ISSUER and "secret" not in json.dumps(body).lower()
    monkeypatch.setattr(sdd_gate.time, "time", lambda: 1_000_000)
    status, body = me.answer({"Authorization": f"Bearer {token()}"})
    assert status == 200 and body["allowed"] is True and body["name"] == "Ada Lovelace" and body["level"] == "developer"
    fake.this_app = False
    fake.level = "account"
    status, body = me.answer({"Authorization": f"Bearer {token({'sub': 'person-3'})}"})
    assert status == 200 and body["allowed"] is False and body["code"] == "level"
    status, body = me.answer({"Authorization": f"Bearer {token({'azp': 'studio'})}"})
    assert status == 401 and body["code"] == "sign_in"


def test_me_with_sign_in_off(fake, monkeypatch):
    monkeypatch.delenv("SPINNER_SIGN_IN")
    me = _load("me", monkeypatch)
    status, body = me.answer({})
    assert status == 200 and body["allowed"] is True and body["signIn"]["sign_in"] == "off"


# ---------------------------------------------------------------------------
# Review fixes
# ---------------------------------------------------------------------------


def test_the_consoles_second_factor_setting_is_enforced(analyze, fake, monkeypatch):
    fake.access = [{"app": "spinner", "state": "active", "second_factor_required": True}]
    monkeypatch.setattr(sdd_gate.time, "time", lambda: 1_000_000)
    status, _head, body = _post(analyze, {"Authorization": f"Bearer {token({'acr': '1'})}"})
    assert status == 401 and body["code"] == "second_factor"
    status, _head, body = _post(analyze, {"Authorization": f"Bearer {token({'acr': '2'})}"})
    assert status == 200 and body["ok"]
    me = _load("me", monkeypatch)
    status, body = me.answer({"Authorization": f"Bearer {token({'acr': '1'})}"})
    assert status == 200 and body["allowed"] is False and body["code"] == "second_factor"
    assert body["signIn"]["mfa_acr"] == ["2"]


def test_odd_answers_refuse_with_a_reason_and_never_run(analyze, fake, monkeypatch):
    monkeypatch.setattr(sdd_gate.time, "time", lambda: 1_000_000)
    # A key id that isn't a string.
    h = _b64(json.dumps({"alg": "RS256", "kid": ["x"]}).encode())
    _hh, p, sig = token().split(".")
    status, _head, body = _post(analyze, {"Authorization": f"Bearer {h}.{p}.{sig}"})
    assert status == 401 and body["code"] == "sign_in"
    # The Console answers something that isn't the expected shape.
    real = sdd_gate._http_json
    monkeypatch.setattr(sdd_gate, "_http_json", lambda url, **k: (200, ["not", "an", "object"]) if url.startswith(CONSOLE) else real(url, **k))
    status, _head, body = _post(analyze, {"Authorization": f"Bearer {token()}"})
    assert status == 503 and body["code"] == "unavailable"


def test_keys_from_the_last_day_still_count_while_sign_in_is_down(fake):
    sdd_gate.verify_token(token(), s(), now=1_000_000)
    fake.keys = None  # Keycloak now answers nonsense
    monkeypatch_calls = len(fake.calls)
    assert sdd_gate.verify_token(token(now=1_000_000 + 3600), s(), now=1_000_000 + 3600)["sub"] == "person-1"
    # Asked once, then not again within the minute.
    sdd_gate.verify_token(token(now=1_000_000 + 3610), s(), now=1_000_000 + 3610)
    assert len([c for c in fake.calls[monkeypatch_calls:] if c.endswith("/certs")]) == 1
    with pytest.raises(sdd_gate.GateError) as err:
        sdd_gate.verify_token(token(now=1_000_000 + 90_000), s(), now=1_000_000 + 90_000)
    assert err.value.status == 503
